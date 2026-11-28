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
      if(ts.isCallExpression(node)&&ts.isPropertyAccessExpression(node.expression)&&/^toLocale(?:Date|Time)?String$/.test(node.expression.name.text)&&node.arguments.length===0)
        violations.push(`${at(node)}: ${node.expression.name.text}() follows the browser's language`);
      ts.forEachChild(node,visit);
    }
    visit(tree);
  }
  assert.deepEqual(violations,[]);
});
