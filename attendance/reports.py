"""Read-only punch reports. Profile metadata is current, punch location is terminal site."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from io import BytesIO
import re
from zoneinfo import ZoneInfo


class Reports:
    def attendance_filter_options(self):
        from .accounts import scope_sql
        from .accounts import employee_scope_sql
        emp_scope, emp_params = employee_scope_sql('employees.id', 'contractor_name')
        dev_scope, dev_params = scope_sql('site')
        with self.connect() as db:
            employees = db.execute(
                'SELECT id,name FROM employees WHERE 1=1' + emp_scope + ' ORDER BY LOWER(name),id', tuple(emp_params)
            ).fetchall()
            contractors = db.execute(
                "SELECT DISTINCT contractor_name FROM employees WHERE contractor_name<>''" + emp_scope + ' ORDER BY contractor_name',
                tuple(emp_params)).fetchall()
            sites = db.execute('SELECT DISTINCT site FROM devices WHERE 1=1' + dev_scope + ' ORDER BY site', tuple(dev_params)).fetchall()
            site_scope, site_params = scope_sql('name')
            employee_sites = db.execute('SELECT name FROM sites WHERE 1=1' + site_scope + ' ORDER BY LOWER(name)', tuple(site_params)).fetchall()
        return {
            'employees': [dict(row) for row in employees],
            'contractors': [row['contractor_name'] for row in contractors],
            'sites': [row['site'] for row in sites],
            'employee_sites': [row['name'] for row in employee_sites],
        }

    def attendance_report(self, group_by='employee', start='', end='', employee_id='',
                          contractor_name='', site='', source='matrix', unassigned=False,
                          limit=100, offset=0, as_of='', employee_group='', employee_site=''):
        if group_by not in ('employee', 'contractor', 'site'):
            raise ValueError('Choose employee, contractor or site report')
        if source not in ('matrix', 'simulator', 'all'):
            raise ValueError('Invalid punch source')
        if type(limit) is not int or not 1 <= limit <= 5000 or type(offset) is not int or not 0 <= offset <= 1000000:
            raise ValueError('Invalid report page')
        if employee_group not in ('', 'worker', 'staff', 'none'):
            raise ValueError('Group filter must be worker, staff or none')
        for value in (employee_id, contractor_name, site, employee_site):
            if not isinstance(value, str) or len(value) > 200:
                raise ValueError('Invalid report filter')
        if contractor_name and unassigned:
            raise ValueError('Choose a contractor or unassigned, not both')
        zone = ZoneInfo('Asia/Kolkata')
        today = datetime.now(zone).date()
        first = date.fromisoformat(start) if start else today - timedelta(days=6)
        last = date.fromisoformat(end) if end else today
        if last < first or (last - first).days > 92:
            raise ValueError('Choose an inclusive date range of 1–93 days')
        base, values, snapshot = self._resolved_punches(
            first, last, employee_id, contractor_name, site, source, unassigned, as_of, employee_group, employee_site
        )
        if group_by == 'employee':
            keys = 'person_key,central_id,employee_name,contractor_name,employee_group,site,day'
            labels = """COALESCE(central_id,'') AS employee_id, employee_name, contractor_name, employee_group, site, day,
                MIN(CASE WHEN central_id IS NULL THEN device_id ELSE '' END) AS unmapped_device_id,
                MIN(CASE WHEN central_id IS NULL THEN employee_id ELSE '' END) AS terminal_user_id"""
        elif group_by == 'contractor':
            keys = 'contractor_name'
            labels = "'' AS employee_id, '' AS employee_name, contractor_name, '' AS employee_group, '' AS site, '' AS day, '' AS unmapped_device_id, '' AS terminal_user_id"
        else:
            keys = 'site'
            labels = "'' AS employee_id, '' AS employee_name, '' AS contractor_name, '' AS employee_group, site, '' AS day, '' AS unmapped_device_id, '' AS terminal_user_id"
        sql = base + f''' SELECT {labels}, COUNT(*) AS punches,
            SUM(CASE WHEN direction='IN' THEN 1 ELSE 0 END) AS in_count,
            SUM(CASE WHEN direction='OUT' THEN 1 ELSE 0 END) AS out_count,
            SUM(CASE WHEN direction='UNKNOWN' THEN 1 ELSE 0 END) AS unknown_count,
            COUNT(DISTINCT person_key) AS identities,
            COUNT(DISTINCT central_id) AS employees,
            COUNT(DISTINCT person_key || ':' || day) AS person_days,
            COUNT(DISTINCT device_id) AS terminals,
            SUM(CASE WHEN central_id IS NULL THEN 1 ELSE 0 END) AS unmapped_punches,
            MIN(occurred_at) AS first_punch, MAX(occurred_at) AS last_punch
            FROM resolved GROUP BY {keys} ORDER BY {keys} LIMIT ? OFFSET ?'''
        with self.connect() as db:
            rows = db.execute(sql, (*values, limit + 1, offset)).fetchall()
        return {'items': [dict(row) for row in rows[:limit]],
                'next_offset': offset + limit if len(rows) > limit else None,
                'as_of': snapshot, 'group_by': group_by, 'start': first.isoformat(), 'end': last.isoformat(),
                'timezone': 'Asia/Kolkata', 'metadata_basis': 'current_employee_profile',
                'site_basis': 'terminal_site', 'source': source,
                'notice': 'Punch records only. First/last times are not paid hours. No absence, shift or overtime calculation. Contractor/name use current employee details.'}


    def attendance_day_punches(self, day='', site='', employee_id='', device_id='', terminal_user_id='', source='matrix', as_of=''):
        """Every punch behind one row of the per-employee report, with the terminal that recorded it."""
        if source not in ('matrix', 'simulator', 'all'):
            raise ValueError('Invalid punch source')
        for value in (day, site, employee_id, device_id, terminal_user_id):
            if not isinstance(value, str) or len(value) > 200:
                raise ValueError('Invalid report filter')
        if not day or not (employee_id or (device_id and terminal_user_id)):
            raise ValueError('Choose a day and a person')
        when = date.fromisoformat(day)
        base, values, _ = self._resolved_punches(when, when, employee_id, '', site, source, False, as_of)
        if employee_id:
            who, extra = 'r.central_id=?', [employee_id]
        else:
            who, extra = 'r.central_id IS NULL AND r.device_id=? AND r.employee_id=?', [device_id, terminal_user_id]
        sql = base + f' SELECT r.occurred_at, dv.name AS terminal, r.site FROM resolved r JOIN devices dv ON dv.id=r.device_id WHERE {who} ORDER BY r.occurred_at LIMIT 500'
        with self.connect() as db:
            rows = db.execute(sql, (*values, *extra)).fetchall()
        return {'items': [dict(row) for row in rows]}

    def _resolved_punches(self, first, last, employee_id='', contractor_name='',
                          site='', source='matrix', unassigned=False, as_of='', employee_group='', employee_site=''):
        zone = ZoneInfo('Asia/Kolkata')
        lower = datetime.combine(first, time.min, zone).astimezone(ZoneInfo('UTC')).isoformat(timespec='microseconds')
        upper = datetime.combine(last + timedelta(days=1), time.min, zone).astimezone(ZoneInfo('UTC')).isoformat(timespec='microseconds')
        # Reference-only events must be resolved by their actual reference field, never a guessed user ID.
        if self.pool:
            reference = "(me.fields::json->>'field-1')"
            terminal_user = "(me.fields::json->>'field-5')"
            day = "TO_CHAR((p.occurred_at::timestamptz AT TIME ZONE 'Asia/Kolkata'), 'YYYY-MM-DD')"
        else:
            reference = "json_extract(me.fields, '$.\"field-1\"')"
            terminal_user = "json_extract(me.fields, '$.\"field-5\"')"
            day = "date(p.occurred_at, '+5 hours', '+30 minutes')"
        from .store import now, timestamp
        snapshot = timestamp(as_of) if as_of else now()
        clauses = ['p.occurred_at>=?', 'p.occurred_at<?', 'p.received_at<=?']
        values = [lower, upper, snapshot]
        if source != 'all':
            clauses.append('d.source=?'); values.append(source)
        if employee_id:
            clauses.append('e.id=?'); values.append(employee_id)
        if contractor_name:
            clauses.append('e.contractor_name=?'); values.append(contractor_name)
        if unassigned:
            clauses.append("COALESCE(e.contractor_name,'')=''")
        if site:
            clauses.append('d.site=?'); values.append(site)
        if employee_group:
            clauses.append('e.id IS NOT NULL AND e.employee_group=?'); values.append('' if employee_group == 'none' else employee_group)
        if employee_site:
            clauses.append('EXISTS (SELECT 1 FROM employee_sites esr WHERE esr.employee_id=e.id AND esr.site=?)'); values.append(employee_site)
        from .accounts import CURRENT
        principal = CURRENT.get()
        if principal is not None and principal.sites is not None:
            names = sorted(principal.sites) or ['\x00no-site']
            clauses.append('d.site IN (' + ','.join('?' for _ in names) + ')'); values.extend(names)
        if principal is not None and principal.contractor:
            clauses.append('e.contractor_name=?'); values.append(principal.contractor)
        base = f'''WITH resolved AS (
            SELECT p.*, d.site, {day} AS day,
              e.id AS central_id, COALESCE(e.name,'Unmapped terminal user') AS employee_name,
              COALESCE(e.contractor_name,'') AS contractor_name, COALESCE(e.employee_group,'') AS employee_group,
              CASE WHEN e.id IS NOT NULL THEN 'employee:' || e.id
                   ELSE 'terminal:' || p.device_id || ':' || p.employee_id END AS person_key
            FROM punches p JOIN devices d ON d.id=p.device_id
            LEFT JOIN matrix_events me ON me.device_id=p.device_id AND me.event_id=p.event_id
            LEFT JOIN employee_devices ed ON ed.device_id=p.device_id AND d.source='matrix' AND (
              (COALESCE({terminal_user},'')<>'' AND ed.terminal_user_id=p.employee_id)
              OR (COALESCE({terminal_user},'')='' AND CAST(ed.reference_id AS TEXT)={reference}))
            LEFT JOIN employees e ON (d.source='matrix' AND e.id=ed.employee_id)
              OR (d.source='simulator' AND e.id=p.employee_id)
            WHERE {' AND '.join(clauses)}
        )'''
        return base, values, snapshot

    def payroll_punch_workbook(self, month, employee_group='', employee_site=''):
        if employee_group not in ('', 'worker', 'staff', 'none') or not isinstance(employee_site, str) or len(employee_site) > 200:
            raise ValueError('Invalid group or site filter')
        if not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', month):
            raise ValueError('Choose a month in YYYY-MM format.')
        year, number = map(int, month.split('-'))
        if not 1900 <= year <= 9998:
            raise ValueError('Choose a month between 1900 and 9998.')
        first = date(year, number, 1)
        last = date(year, number, monthrange(year, number)[1])
        base, values, _ = self._resolved_punches(first, last, employee_group=employee_group, employee_site=employee_site)
        sql = base + """ SELECT central_id, occurred_at FROM resolved
            WHERE direction IN ('IN','OUT')
            ORDER BY central_id, occurred_at, id LIMIT 1048576"""

        from xlsxwriter import Workbook

        output = BytesIO()
        zone = ZoneInfo('Asia/Kolkata')
        written = skipped = 0
        with self.connect() as db, Workbook(output, {'constant_memory': True}) as workbook:
            sheet = workbook.add_worksheet('Punch Import')
            heading = workbook.add_format({'bold': True, 'bg_color': '#FF0000', 'font_color': '#FFFFFF'})
            sheet.set_column('A:A', 23)
            sheet.set_column('B:B', 18)
            sheet.set_column('C:C', 13)
            sheet.write_row(0, 0, ['EMPLOYEE CODE', 'PUNCH DATE', 'TIME'], heading)
            for index, row in enumerate(iter(db.execute(sql, tuple(values))), 1):
                if index >= 1048576:
                    raise ValueError('This month exceeds the limit for one Excel import worksheet.')
                if row['central_id'] is None:
                    skipped += 1
                    continue
                punch = datetime.fromisoformat(row['occurred_at']).astimezone(zone)
                written += 1
                sheet.write_string(written, 0, row['central_id'])
                sheet.write_string(written, 1, punch.strftime('%d/%m/%Y'))
                sheet.write_string(written, 2, punch.strftime('%H:%M'))
        return output.getvalue(), written, skipped
