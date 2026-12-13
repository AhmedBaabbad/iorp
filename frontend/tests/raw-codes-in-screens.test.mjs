import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import ts from 'typescript';

// A screen never prints a stored code as it is: a unit (roll), a product key, the English name a reference reason is
// kept by, or a date in the browser's own language. Each goes through its display helper (UnitLabel / useUnitLabel,
// useProductName, useReferenceText, useFormatter), so the selected language is the one on screen.
const CODES=new Set(['unit','weight_unit','product_type','spec_product_type','reason_code','primary_skill']);
// Units of quality test parameters are free text typed by the organization (mm, N/mm²), not unit codes.
const FREE_TEXT_UNITS=new Set([
  'features/quality-certificates/components/CertificateDetail.tsx',
  'features/quality-specifications/components/SpecificationDetail.tsx',
  'features/quality-specifications/components/SpecificationForm.tsx',
  'features/quality-specifications/components/TestParametersPage.tsx',
]);

function rawCode(expression){
  let node=expression;
  if(ts.isBinaryExpression(node)&&node.operatorToken.kind===ts.SyntaxKind.QuestionQuestionToken)node=node.left;
  return (ts.isPropertyAccessExpression(node)||ts.isPropertyAccessChain?.(node))&&CODES.has(node.name.text)?node.name.text:null;
}

test('screens show units, products, reference reasons and dates in the selected language',()=>{
  const root=new URL('../src/',import.meta.url),violations=[];
  for(const path of readdirSync(root,{recursive:true}).filter(p=>p.endsWith('.tsx'))){
    const file=path.replaceAll('\\','/'),source=readFileSync(new URL(file,root),'utf8');
    const tree=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
    const at=node=>`${file}:${tree.getLineAndCharacterOfPosition(node.getStart(tree)).line+1}`;
    function visit(node){
      if(ts.isJsxExpression(node)&&node.expression&&(ts.isJsxElement(node.parent)||ts.isJsxFragment(node.parent))){
        const code=rawCode(node.expression);
        if(code&&!(FREE_TEXT_UNITS.has(file)&&code==='unit'))violations.push(`${at(node)}: {…${code}} printed raw`);
      }
      // t("plannedOf", {unit: item.unit}): a value handed to a message is printed as it is too.
      if(ts.isCallExpression(node)&&node.arguments.length>=2&&ts.isStringLiteralLike(node.arguments[0])&&ts.isObjectLiteralExpression(node.arguments[1]))
        for(const property of node.arguments[1].properties){
          const code=ts.isPropertyAssignment(property)?rawCode(property.initializer):null;
          if(code&&!(FREE_TEXT_UNITS.has(file)&&code==='unit'))violations.push(`${at(property)}: message value …${code} passed raw`);
        }
      if(ts.isCallExpression(node)&&ts.isPropertyAccessExpression(node.expression)&&/^toLocale(?:Date|Time)?String$/.test(node.expression.name.text)&&node.arguments.length===0)
        violations.push(`${at(node)}: ${node.expression.name.text}() follows the browser's language`);
      ts.forEachChild(node,visit);
    }
    visit(tree);
  }
  assert.deepEqual(violations,[]);
});

// A specification is named by the product catalogue (master data): every screen that lists one passes the template's
// properties (or goes through features/masterdata/spec-display.tsx), never its own dictionary of names.
const SPEC_NAMED_ELSEWHERE=new Set([
  'lib/spec-value.ts','lib/units.ts', // the helpers themselves; units.ts prints values only
  'features/complaints/history.ts',   // the server stores the measured values already named in each language
]);
test('specifications are named by the product catalogue',()=>{
  const root=new URL('../src/',import.meta.url),violations=[];
  for(const path of readdirSync(root,{recursive:true}).filter(p=>/\.tsx?$/.test(p))){
    const file=path.replaceAll('\\','/');
    if(SPEC_NAMED_ELSEWHERE.has(file))continue;
    const source=readFileSync(new URL(file,root),'utf8');
    const tree=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,file.endsWith('x')?ts.ScriptKind.TSX:ts.ScriptKind.TS);
    function visit(node){
      if(ts.isCallExpression(node)&&ts.isIdentifier(node.expression)&&['specificationRows','formatSpecification'].includes(node.expression.text)){
        const options=node.arguments[1],named=options&&ts.isObjectLiteralExpression(options)&&options.properties.some(p=>p.name&&['properties','label','valuesOnly'].includes(p.name.getText(tree)));
        if(!named)violations.push(`${file}:${tree.getLineAndCharacterOfPosition(node.getStart(tree)).line+1}: ${node.expression.text} without the template's properties`);
      }
      if(ts.isVariableDeclaration(node)&&/^SPEC_(NAMES|LABELS)$/.test(node.name.getText(tree)))violations.push(`${file}: its own dictionary of specification names`);
      ts.forEachChild(node,visit);
    }
    visit(tree);
  }
  assert.deepEqual(violations,[]);
});
