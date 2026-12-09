import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import { Activity, Building2, ChartNoAxesColumn, CloudDownload, Fingerprint, History, LayoutDashboard, LockKeyhole, Menu, MonitorSmartphone, Plus, Radio, RotateCcw, ScanLine, Search, UsersRound } from 'lucide-react'
import { Button } from './ui/button'
import { Card } from './ui/card'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from './ui/command'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from './ui/sheet'

const sections = [
  {title: 'Workspace', pages: [
    {path:'/', name:'Overview', icon:LayoutDashboard},
    {path:'/employees', name:'Employees', icon:UsersRound},
    {path:'/punches', name:'Punch history', icon:History},
    {path:'/reports', name:'Reports', icon:ChartNoAxesColumn},
  ]},
  {title: 'Terminal management', pages: [
    {path:'/terminals', name:'Terminals', icon:MonitorSmartphone},
    {path:'/enrolment', name:'Enrolment', icon:Fingerprint},
    {path:'/offline-registrations', name:'Offline users', icon:CloudDownload},
  ]},
]
const actions = [{path:'/employees/new',name:'Add employee',icon:Plus}]
function viewState() {
  return { locked: document.body.classList.contains('is-locked'), path: location.pathname }
}
function useView() {
  const [view, setView] = useState(viewState)
  useEffect(() => {
    const update = () => setView(viewState())
    window.addEventListener('omnis-route', update)
    update()
    return () => window.removeEventListener('omnis-route', update)
  }, [])
  return view
}
function Brand() {
  return <a className="omnis-brand" data-nav href="/"><span className="brand-symbol"><ScanLine aria-hidden="true"/></span>Omnis</a>
}
function Navigation({path, onSelect}: {path:string,onSelect?:()=>void}) {
  return <nav aria-label="Main navigation" className="shell-nav">{sections.map(section=><div key={section.title}>
    <p>{section.title}</p>{section.pages.map(({path:href,name,icon:Icon})=>{
      const active=href==='/'?path==='/':path===href||path.startsWith(href+'/')
      return <a href={href} key={href} data-nav aria-current={active?'page':undefined} onClick={onSelect}>
        <Icon aria-hidden="true"/>{name}</a>
    })}
  </div>)}</nav>
}
function Sidebar() {
  const {path,locked}=useView()
  return <><Brand/>{!locked&&<Navigation path={path}/>}<div className="tenant"><Building2/><div><strong>Parason</strong><small>Workforce operations</small></div></div></>
}
const shortcut = /Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K'
function Tools() {
  const {path,locked}=useView()
  const [menu,setMenu]=useState(false), [search,setSearch]=useState(false)
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(!locked&&(e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault();setMenu(false);setSearch(open=>!open)
      }
    }
    document.addEventListener('keydown',key)
    return ()=>document.removeEventListener('keydown',key)
  },[locked])
  useEffect(()=>{setMenu(false);setSearch(false)},[path,locked])
  if(locked)return <div className="topbar locked-tools"><Brand/><span><LockKeyhole/>Administrator portal</span></div>
  return <div className="topbar">
    <Sheet open={menu} onOpenChange={setMenu}><SheetTrigger asChild><Button variant="outline" className="mobile-trigger" aria-label="Open navigation"><Menu/></Button></SheetTrigger>
      <SheetContent side="left" className="nav-sheet"><SheetHeader><SheetTitle>Omnis</SheetTitle><SheetDescription>Parason workforce operations</SheetDescription></SheetHeader><Navigation path={path} onSelect={()=>setMenu(false)}/></SheetContent>
    </Sheet>
    <span className="crumb"><Building2/>Parason <b>/</b> Workspace</span>
    <Button variant="outline" className="search-trigger" onClick={()=>setSearch(true)}><Search/>Search workspace <kbd>{shortcut}</kbd></Button>
    <CommandDialog open={search} onOpenChange={setSearch} title="Search workspace" description="Choose a page or action." className="omnis-command" showCloseButton={false}>
      <CommandInput placeholder="Search pages and actions…" aria-label="Search pages and actions"/>
      <CommandList><CommandEmpty>No matching pages or actions.</CommandEmpty>{[...sections,{title:'Actions',pages:actions}].map(({title,pages})=><CommandGroup key={title} heading={title}>{pages.map(({path,name,icon:Icon})=><CommandItem key={path} value={name} onSelect={()=>{
        setSearch(false);window.dispatchEvent(new CustomEvent('omnis-navigate',{detail:path}))
      }}><Icon/>{name}</CommandItem>)}</CommandGroup>)}</CommandList>
    </CommandDialog>
  </div>
}
const metrics=[
  {id:'device-count', label:'Registered terminals', detail:'Across all sites',icon:MonitorSmartphone},
  {id:'online-count', label:'Communicating', detail:'Recent terminal contact',icon:Radio},
  {id:'punch-count', label:'Stored punches', detail:'Accepted attendance records',icon:Activity},
  {id:'duplicate-count', label:'Retries handled', detail:'Duplicate events received',icon:RotateCcw},
]
function Metrics() {
  return <>{metrics.map(({id,label,detail,icon:Icon})=><Card key={id} className="metric"><div className="metric-heading"><p>{label}</p><Icon/></div><strong id={id}>0</strong><span>{detail}</span></Card>)}</>
}
function ReportPresets() {
  const setRange=(days:number)=>{
    const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
    const start=new Date(today+'T00:00:00Z')
    start.setUTCDate(start.getUTCDate()-days+1)
    const from=document.getElementById('report-start') as HTMLInputElement
    const to=document.getElementById('report-end') as HTMLInputElement
    from.value=start.toISOString().slice(0,10)
    to.value=today
    const form=document.getElementById('report-filters') as HTMLFormElement
    form.requestSubmit()
  }
  return <div className="presets" role="group" aria-label="Report date presets">
    {[1,7,30].map(days=><Button variant="outline" key={days} onClick={()=>setRange(days)}>{days===1?'Today':'Last '+days+' days'}</Button>)}
  </div>
}
flushSync(()=>{
  createRoot(document.getElementById('report-presets')!).render(<ReportPresets/>)
  createRoot(document.getElementById('sidebar')!).render(<Sidebar/>)
  createRoot(document.getElementById('workspace-tools')!).render(<Tools/>)
  createRoot(document.getElementById('overview-metrics')!).render(<Metrics/>)
})
