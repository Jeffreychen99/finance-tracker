import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import {readFileSync} from 'node:fs';
class Node{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.className='';this.attrs={};this.value='';}
 get childNodes(){return this.children}get parentElement(){return this.parent||null}
 classList={add:(...names)=>{this.className=[...new Set([...this.className.split(' ').filter(Boolean),...names])].join(' ')}};
 setAttribute(k,v){this.attrs[k]=v}
 remove(){if(this.parent){this.parent.children=this.parent.children.filter(n=>n!==this);this.parent=null}}
 append(...nodes){for(const n of nodes){n.remove();n.parent=this;this.children.push(n)}}
 replaceWith(node){const parent=this.parent,index=parent.children.indexOf(this);node.remove();parent.children[index]=node;node.parent=parent;this.parent=null}
 replaceChildren(...nodes){for(const n of [...this.children])n.remove();this.append(...nodes)}
 querySelector(selector){const match=(e,s)=>s.startsWith('.')?e.className.split(' ').includes(s.slice(1)):s.startsWith('#')?e.id===s.slice(1):s==='[role=status]'&&e.attrs.role==='status';
 for(const part of selector.split(',')){const direct=part.startsWith(':scope > '),s=direct?part.slice(9):part;for(const child of this.children){if(match(child,s))return child;if(!direct){const nested=child.querySelector(s);if(nested)return nested}}}return null;}
}
function setup(){const window={};vm.runInNewContext(readFileSync(new URL('./finance-shell.js',import.meta.url),'utf8'),{window,document:{createElement:tag=>new Node(tag),querySelectorAll:()=>[]}});return window.HubFinanceShell;}
function page(kind){const host=new Node(),root=new Node();if(kind!=='accounts'){root.className=kind==='investing'?'wrap':'w';host.append(root)}const body=kind==='accounts'?host:root;const field=new Node('input');field.value='Preserve unsaved draft';body.append(field);let form,status,scope;
 if(kind!=='accounts'){form=new Node('form');form.className='finance-refresh-form';form.identity=kind;status=new Node('span');status.setAttribute('role','status');form.append(status);body.append(form)}
 if(kind==='spending'){scope=new Node('header');scope.id='spending-tools';scope.append(new Node('select'));body.append(scope)}
 return {host,field,form,status,scope};}
test('all Finance server wrappers normalize to the same shell without cloning fields',()=>{const shell=setup();for(const kind of ['investing','spending','accounts']){const p=page(kind),body=shell.mount(p.host);assert.equal(p.host.children.length,2);assert.equal(p.host.children[0].className,'finance-shell-header');assert.ok(body.className.includes('finance-body'));assert.equal(p.field.parentElement,body);assert.equal(p.field.value,'Preserve unsaved draft');assert.equal(shell.mount(p.host),body);assert.equal(p.host.children.length,2);if(p.scope)assert.equal(p.scope.parentElement.className,'finance-toolbar');}});
test('persistent refresh slot switches to the current original form and clears on Accounts',()=>{const shell=setup(),refreshSlot=new Node(),refreshFeedback=new Node();for(const kind of ['investing','spending','accounts','investing']){const p=page(kind);shell.mount(p.host,{refreshSlot,refreshFeedback});assert.equal(refreshSlot.parentElement.className,'finance-toolbar');if(p.form){assert.equal(refreshSlot.children[0],p.form);assert.equal(p.form.identity,kind);assert.equal(refreshFeedback.children[0],p.status);assert.equal(refreshSlot.children.length,1)}else{assert.equal(refreshSlot.children.length,0);assert.equal(refreshFeedback.children.length,0)}}});

test('sibling navigation preserves the actual header, title, BACK and toolbar nodes',()=>{
 const shell=setup(),host=new Node(),refreshSlot=new Node(),refreshFeedback=new Node();let oldBody;
 for(const kind of ['investing','spending','accounts','investing']){
  const incoming=page(kind);shell.mount(host,{content:incoming.host,refreshSlot,refreshFeedback});
  const header=host.children[0],toolbar=header.querySelector('.finance-toolbar');
  if(!oldBody){header.marker=new Node();header.marker.className='melee-scene-title';header.back=new Node('a');header.append(header.marker,header.back);host.firstHeader=header;host.firstToolbar=toolbar;}
  assert.equal(host.children[0],host.firstHeader);assert.equal(toolbar,host.firstToolbar);assert.equal(header.marker.parentElement,header);assert.equal(header.back.parentElement,header);
  const body=host.children[1];assert.equal(incoming.field.parentElement,body);if(oldBody)assert.equal(oldBody.parentElement,null);oldBody=body;
 }
});
