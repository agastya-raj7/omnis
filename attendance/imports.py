"""Bulk employee import from an Excel template (download template -> fill -> upload -> preview -> import).

The template has drop-downs (Group, sites, Active) fed from a hidden Lists sheet. Uploads are parsed
with openpyxl in read-only mode (defusedxml installed so XML is parsed safely), checked row by row,
and only applied when the operator confirms. Each row is saved through save_employee, so the same
validation, scope rules and audit trail apply as for the form.
"""
import re
from io import BytesIO

from .errors import Conflict, NotFound

MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024
MAX_ZIP_MEMBERS, MAX_ZIP_MEMBER, MAX_ZIP_TOTAL = 60, 20 * 1024 * 1024, 30 * 1024 * 1024  # inflated sizes
MAX_SCANNED_ROWS, MAX_SCANNED_COLUMNS = 20000, 64
HEADERS = ['Employee ID', 'Full name', 'Group', 'Main site', 'Site 2', 'Site 3', 'Site 4', 'Contractor', 'Active']
HELP = {
    'Employee ID': 'Required. Letters, numbers, dots, underscores or hyphens, e.g. PMI-1698. An existing ID updates that employee.',
    'Full name': 'Required. As it should appear in Omnis.',
    'Group': 'Required. Choose Worker or Staff from the list.',
    'Main site': 'Required. Choose from the list (Administration → Sites).',
    'Site 2': 'Optional extra site where the person also works.',
    'Site 3': 'Optional extra site.',
    'Site 4': 'Optional extra site.',
    'Contractor': 'Optional. Choose from the list (Administration → Contractors). Leave empty for company employees.',
    'Active': 'Yes (default) or No. Inactive people cannot punch with their face.',
}
GROUPS = {'worker': 'worker', 'staff': 'staff'}
YES = {'yes', 'y', 'true', '1', 'active'}
NO = {'no', 'n', 'false', '0', 'inactive'}
ID_PATTERN = re.compile(r'[A-Za-z0-9._-]{1,80}')


def _text(value):
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel turns 1698 into 1698.0
    return ' '.join(str(value).split())


class Imports:
    # ------------------------------------------------------------------ template
    def employee_export(self, search='', filters=None):
        """The employee list as shown (same search and column filters) as a workbook. Returns (bytes, rows)."""
        from xlsxwriter import Workbook
        people, after = [], ''
        while True:
            page = self.employees(search, after, 200, filters=filters)
            people += page['items']
            if not page['next'] or len(people) >= 20000:
                break
            after = page['next']
        states = {'none': 'Not set up', 'face': 'Face registered', 'pending': 'On terminal, no face yet'}
        headers = ['Employee ID', 'Full name', 'Group', 'Contractor', 'Main site', 'All sites', 'On terminals',
                   'Face registered on', 'Terminal status', 'Status']
        widths = [16, 30, 11, 24, 18, 30, 30, 30, 24, 10]
        output = BytesIO()
        with Workbook(output, {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False, 'strings_to_numbers': False}) as book:
            book.set_properties({'title': 'Omnis employees', 'company': 'Parason'})
            head = book.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#175B49', 'border': 1, 'border_color': '#0F3D31', 'valign': 'vcenter'})
            text = book.add_format({'num_format': '@'})
            sheet = book.add_worksheet('Employees')
            for col, (name, width) in enumerate(zip(headers, widths)):
                sheet.set_column(col, col, width, text)
                sheet.write_string(0, col, name, head)
            for row, e in enumerate(people, 1):
                values = [e['id'], e['name'], self.EMPLOYEE_GROUPS.get(e['employee_group'], ''), e['contractor_name'], e['site'],
                          ', '.join(e['sites']), ', '.join(t['device_name'] for t in e['terminals']),
                          ', '.join(t['device_name'] for t in e['terminals'] if 'face' in t['enrolled']),
                          states[self.terminal_state(e)], 'Active' if e['active'] else 'Inactive']
                for col, value in enumerate(values):
                    sheet.write_string(row, col, str(value or ''))
            sheet.freeze_panes(1, 2)
            sheet.autofilter(0, 0, max(len(people), 1), len(headers) - 1)
        return output.getvalue(), len(people)

    def employee_template(self, include_existing=False):
        from xlsxwriter import Workbook
        from .accounts import CURRENT
        principal = CURRENT.get()
        sites = [s['name'] for s in self.sites() if s['active'] and (principal is None or principal.sites is None or s['name'] in principal.sites)]
        contractors = [c['name'] for c in self.contractors() if c['active'] and (principal is None or not principal.contractor or c['name'] == principal.contractor)]
        existing = []
        if include_existing:
            after = ''
            while True:
                page = self.employees(after=after, limit=200)
                existing += page['items']
                if not page['next'] or len(existing) >= MAX_ROWS:
                    break
                after = page['next']
        output = BytesIO()
        # strings_to_*: False -> names/contractors starting with '=' or 'http' stay plain text (no formula injection).
        with Workbook(output, {'in_memory': True, 'strings_to_formulas': False, 'strings_to_urls': False}) as book:
            book.set_properties({'title': 'Omnis employee import', 'company': 'Parason'})
            head = book.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#175B49', 'border': 1, 'border_color': '#0F3D31',
                                    'valign': 'vcenter', 'text_wrap': True})
            need = book.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#133431', 'border': 1, 'border_color': '#0F3D31',
                                    'valign': 'vcenter', 'text_wrap': True})
            text = book.add_format({'num_format': '@'})
            sheet = book.add_worksheet('Employees')
            lists = book.add_worksheet('Lists')
            guide = book.add_worksheet('How to fill')
            # Lists (hidden) feed the drop-downs.
            lists.write_row(0, 0, ['Sites', 'Contractors', 'Group', 'Active'])
            lists.write_column(1, 0, sites or ['(add sites in Omnis first)'])
            lists.write_column(1, 1, contractors or [''])
            lists.write_column(1, 2, ['Worker', 'Staff'])
            lists.write_column(1, 3, ['Yes', 'No'])
            lists.hide()
            widths = [16, 28, 11, 22, 18, 18, 18, 24, 9]
            for col, (name, width) in enumerate(zip(HEADERS, widths)):
                sheet.set_column(col, col, width, text if col == 0 else None)
                sheet.write(0, col, name + (' *' if name in ('Employee ID', 'Full name', 'Group', 'Main site') else ''),
                            need if name in ('Employee ID', 'Full name', 'Group', 'Main site') else head)
                sheet.write_comment(0, col, HELP[name], {'x_scale': 1.6, 'y_scale': 1.1})
            sheet.set_row(0, 30)
            sheet.freeze_panes(1, 2)
            last = MAX_ROWS
            site_range = f"=Lists!$A$2:$A${len(sites or [1]) + 1}"
            sheet.data_validation(1, 2, last, 2, {'validate': 'list', 'source': '=Lists!$C$2:$C$3', 'error_title': 'Group',
                                                  'error_message': 'Choose Worker or Staff.', 'input_title': 'Group', 'input_message': 'Worker or Staff'})
            sheet.data_validation(1, 3, last, 6, {'validate': 'list', 'source': site_range, 'error_title': 'Site',
                                                  'error_message': 'Choose a site from the list. New sites are added in Omnis → Administration → Sites.'})
            if contractors:
                sheet.data_validation(1, 7, last, 7, {'validate': 'list', 'source': f"=Lists!$B$2:$B${len(contractors) + 1}",
                                                      'error_title': 'Unknown contractor',
                                                      'error_message': 'Choose a contractor from the list. An Owner can add one under Administration → Contractors.'})
            sheet.data_validation(1, 8, last, 8, {'validate': 'list', 'source': '=Lists!$D$2:$D$3', 'error_title': 'Active',
                                                  'error_message': 'Choose Yes or No.'})
            for row, e in enumerate(existing, 1):
                extra = [s for s in (e.get('sites') or []) if s != e['site']][:3]
                sheet.write_string(row, 0, e['id'])
                sheet.write_row(row, 1, [e['name'], {'worker': 'Worker', 'staff': 'Staff'}.get(e.get('employee_group'), ''), e['site'],
                                         *(extra + [''] * (3 - len(extra))), e.get('contractor_name') or '', 'Yes' if e['active'] else 'No'])
            sheet.autofilter(0, 0, max(len(existing), 1), len(HEADERS) - 1)
            sheet.activate()
            # Guide
            title = book.add_format({'bold': True, 'font_size': 16, 'font_color': '#133431'})
            bold = book.add_format({'bold': True})
            wrap = book.add_format({'text_wrap': True, 'valign': 'top'})
            guide.set_column(0, 0, 18); guide.set_column(1, 1, 90)
            guide.write(0, 0, 'Omnis — employee import', title)
            steps = ['Fill one person per row on the “Employees” sheet. Columns marked * are required.',
                     'Use the drop-downs for Group, sites and Active. Sites come from Omnis → Administration → Sites.',
                     'Save the file (.xlsx) and upload it in Omnis → Employees → Import from Excel.',
                     'Omnis checks every row and shows a preview first. Nothing is saved until you click Import.',
                     'An Employee ID that already exists updates that person (name, group, sites, contractor, active).']
            for i, step in enumerate(steps, 2):
                guide.write(i, 0, f'Step {i - 1}', bold); guide.write(i, 1, step, wrap)
            guide.write(8, 0, 'Column', bold); guide.write(8, 1, 'What to enter', bold)
            for i, name in enumerate(HEADERS, 9):
                guide.write(i, 0, name); guide.write(i, 1, HELP[name], wrap)
            guide.write(19, 0, 'Example', bold)
            guide.write_row(20, 0, ['PMI-2001', 'Ramesh Patil · Worker · Bhandara (+ Corporate Office) · Contractor: (empty) · Active: Yes'])
            guide.write(22, 0, f'Up to {MAX_ROWS} rows per file. Do not rename the sheet or the column headings.', bold)
        return output.getvalue()

    # ------------------------------------------------------------------ parse + check
    def _read_rows(self, data):
        if not data or len(data) > MAX_BYTES:
            raise ValueError('Upload an .xlsx file of at most 5 MB')
        if data[:2] != b'PK':
            raise ValueError('That is not an Excel .xlsx file. Use the Omnis template and save as .xlsx.')
        # Decompression-bomb guard: an .xlsx is a zip; bound what it may inflate to before openpyxl reads it.
        import zipfile
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                members = archive.infolist()
        except zipfile.BadZipFile:
            raise ValueError('The file could not be read as an Excel workbook. Save it as .xlsx and try again.') from None
        if (len(members) > MAX_ZIP_MEMBERS or any(m.file_size > MAX_ZIP_MEMBER for m in members)
                or sum(m.file_size for m in members) > MAX_ZIP_TOTAL):
            raise ValueError('The workbook is too large or too complex. Use the Omnis template with only the employee rows.')
        from openpyxl import load_workbook
        try:
            book = load_workbook(BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ValueError('The file could not be read as an Excel workbook. Save it as .xlsx and try again.') from None
        try:
            sheet = book['Employees'] if 'Employees' in book.sheetnames else book.worksheets[0]
            rows = sheet.iter_rows(values_only=True)
            header = next(rows, None)
            if not header:
                raise ValueError('The Employees sheet is empty')
            names = [re.sub(r'[^a-z0-9]', '', _text(h).lower()) for h in header]
            index = {}
            for wanted in HEADERS:
                key = re.sub(r'[^a-z0-9]', '', wanted.lower())
                if key in names:
                    index[wanted] = names.index(key)
            missing = [h for h in ('Employee ID', 'Full name', 'Group', 'Main site') if h not in index]
            if missing:
                raise ValueError(f"Column(s) missing: {', '.join(missing)}. Download a fresh template from Omnis.")
            result = []
            for number, values in enumerate(rows, 2):
                if number > MAX_SCANNED_ROWS:
                    raise ValueError('The Employees sheet has too many rows. Delete the empty rows below the data and try again.')
                values = values[:MAX_SCANNED_COLUMNS]
                cells = {h: _text(values[i]) if i < len(values) else '' for h, i in index.items()}
                if not any(cells.values()):
                    continue
                if len(result) >= MAX_ROWS:
                    raise ValueError(f'At most {MAX_ROWS} employees per file')
                result.append((number, cells))
            return result
        finally:
            book.close()

    def import_employees(self, data, apply=False):
        """Preview (apply=False) or apply an uploaded template. Returns per-row outcomes and totals."""
        from .accounts import CURRENT
        principal = CURRENT.get()
        rows = self._read_rows(data)
        if not rows:
            raise ValueError('No employees found in the file. Fill rows under the headings on the Employees sheet.')
        master = {s['name']: s['active'] for s in self.sites()}
        contractor_master = {c['name']: c['active'] for c in self.contractors()}
        seen, outcomes = {}, []
        for number, cells in rows:
            errors, key = [], cells.get('Employee ID', '')
            name, group_text = cells.get('Full name', ''), cells.get('Group', '').lower()
            if not ID_PATTERN.fullmatch(key):
                errors.append('Employee ID is missing or has characters other than letters, numbers, . _ -')
            elif key.lower() in seen:
                errors.append(f'Employee ID repeats row {seen[key.lower()]}')
            else:
                seen[key.lower()] = number
            if not name or len(name) > 200:
                errors.append('Full name is required (max 200 characters)')
            group = GROUPS.get(group_text)
            if not group:
                errors.append('Group must be Worker or Staff')
            sites = list(dict.fromkeys(s for s in (cells.get('Main site', ''), cells.get('Site 2', ''), cells.get('Site 3', ''), cells.get('Site 4', '')) if s))
            if not cells.get('Main site'):
                errors.append('Main site is required')
            contractor = cells.get('Contractor', '')
            if len(contractor) > 200:
                errors.append('Contractor is longer than 200 characters')
            active_text = cells.get('Active', '').lower()
            if active_text and active_text not in YES | NO:
                errors.append('Active must be Yes or No')
            active = active_text not in NO
            existing = None
            if not errors:
                try:
                    existing = self.employee(key)
                except NotFound:
                    existing = None
                    if principal is not None and principal.sites is not None and self._employee_exists(key):
                        errors.append('This Employee ID belongs to someone at a site you cannot see')
            if contractor and len(contractor) <= 200 and not (existing and contractor == (existing.get('contractor_name') or '')):
                if contractor not in contractor_master:
                    errors.append(f'Contractor “{contractor}” is not in Omnis (Administration → Contractors)')
                elif not contractor_master[contractor]:
                    errors.append(f'Contractor “{contractor}” is inactive')
            for site in sites:
                if site not in master:
                    errors.append(f'Site “{site}” is not in Omnis (Administration → Sites)')
                elif not master[site] and not (existing and site in existing['sites']):
                    errors.append(f'Site “{site}” is inactive')
                elif principal is not None and principal.sites is not None and site not in principal.sites:
                    errors.append(f'You cannot use site “{site}”')
            outcome = {'row': number, 'employee_id': key, 'name': name, 'group': group or '', 'sites': sites,
                       'contractor_name': contractor, 'active': active, 'errors': errors}
            if errors:
                outcome['action'] = 'error'
            elif existing is None:
                outcome['action'] = 'create'
            else:
                hidden = [s for s in existing['sites'] if principal is not None and principal.sites is not None and s not in principal.sites]
                final_sites = list(dict.fromkeys([*sites, *hidden]))
                outcome['sites'] = final_sites
                changes = []
                if existing['name'] != name: changes.append('name')
                if (existing.get('employee_group') or '') != group: changes.append('group')
                if sorted(existing['sites']) != sorted(final_sites) or existing['site'] != final_sites[0]: changes.append('sites')
                if (existing.get('contractor_name') or '') != contractor: changes.append('contractor')
                if bool(existing['active']) != active: changes.append('active')
                outcome['changes'] = changes
                outcome['action'] = 'update' if changes else 'unchanged'
                outcome['version'] = existing['version']
            outcomes.append(outcome)
        if apply:
            for outcome in outcomes:
                if outcome['action'] not in ('create', 'update'):
                    continue
                payload = {'name': outcome['name'], 'sites': outcome['sites'], 'site': outcome['sites'][0],
                           'employee_group': outcome['group'], 'contractor_name': outcome['contractor_name'], 'active': outcome['active']}
                try:
                    if outcome['action'] == 'create':
                        self.save_employee({**payload, 'id': outcome['employee_id']})
                    else:
                        self.save_employee({**payload, 'version': outcome['version']}, outcome['employee_id'])
                    outcome['saved'] = True
                except (ValueError, Conflict, NotFound) as error:
                    outcome['saved'] = False
                    outcome['errors'] = [str(error)]
                    outcome['action'] = 'error'
            with self.connect() as db:
                totals = self._import_totals(outcomes)
                self._audit(db, 'employee.imported', '', f"created={totals['created']} updated={totals['updated']} "
                            f"unchanged={totals['unchanged']} errors={totals['errors']}")
        return {'applied': apply, 'totals': self._import_totals(outcomes), 'rows': outcomes}

    def _employee_exists(self, key):
        with self.connect() as db:
            return bool(db.execute('SELECT 1 FROM employees WHERE id=?', (key,)).fetchone())

    @staticmethod
    def _import_totals(outcomes):
        count = lambda action: sum(1 for o in outcomes if o['action'] == action)
        return {'rows': len(outcomes), 'created': count('create'), 'updated': count('update'),
                'unchanged': count('unchanged'), 'errors': count('error')}
