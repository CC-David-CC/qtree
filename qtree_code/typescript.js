// Compiler API only. No project plugins, scripts or network access.
const ts = require('/tools/node_modules/typescript');
const paths = process.argv.slice(2);
const program = ts.createProgram(paths, {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.NodeNext,
  moduleResolution: ts.ModuleResolutionKind.NodeNext, allowJs: true, checkJs: true,
  noEmit: true, jsx: ts.JsxEmit.Preserve, types: [], skipLibCheck: true
});
const tc = program.getTypeChecker();
const facts = [];
for (const path of paths) {
  const file = program.getSourceFile(path);
  if (!file) continue;
  function visit(n) {
    if (ts.isIdentifier(n)) {
      let s = tc.getSymbolAtLocation(n);
      if (s && (s.flags & ts.SymbolFlags.Alias)) s = tc.getAliasedSymbol(s);
      const defs = s?.declarations || [];
      if (defs.length === 1) {
        const d = defs[0], src = d.getSourceFile();
        const target = src.fileName.replace(/^\/work\//,'');
        if (paths.includes(target)) {
          const at = file.getLineAndCharacterOfPosition(n.getStart());
          const line = src.getLineAndCharacterOfPosition(d.getStart()).line + 1;
          facts.push([path,at.line+1,n.text,target,line,tc.typeToString(tc.getTypeAtLocation(n)).slice(0,140),at.character]);
        }
      }
    }
    ts.forEachChild(n,visit);
  }
  visit(file);
}
process.stdout.write(JSON.stringify(facts));
