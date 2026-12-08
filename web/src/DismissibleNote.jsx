import React,{useState} from 'react';
import {X} from 'lucide-react';

export default function DismissibleNote({as:Tag='div',children,className='',...props}){
 const [closed,setClosed]=useState(false);
 if(closed)return null;
 return <Tag {...props} className={`${className} dismissible-note`}>
  {children}
  <button type="button" className="note-close" aria-label="Close note" title="Close note" onClick={()=>setClosed(true)}><X size={18}/></button>
 </Tag>;
}
