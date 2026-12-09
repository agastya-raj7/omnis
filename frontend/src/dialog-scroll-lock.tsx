import { useLayoutEffect } from 'react'

// The portal stylesheet handles overflow and reserves the scrollbar gutter.
let openDialogs=0
export function RemoveScrollBar() {
  useLayoutEffect(()=>{
    openDialogs++
    document.body.classList.add('dialog-open')
    return ()=>{
      openDialogs--
      if(openDialogs===0)document.body.classList.remove('dialog-open')
    }
  },[])
  return null
}
