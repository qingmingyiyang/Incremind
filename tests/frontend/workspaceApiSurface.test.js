import fs from 'node:fs';
import { createRequire } from 'node:module';
import { URL as NodeURL, fileURLToPath, pathToFileURL } from 'node:url';
import { expect, it } from 'vitest';

const frontend = new NodeURL('../../src/frontend/package.json', import.meta.url);
const require = createRequire(frontend);
const { parseAst } = await import(pathToFileURL(require.resolve('rolldown/parseAst')).href);

it('exports the workspace methods still used by product entry points', () => {
  const filename = fileURLToPath(new NodeURL('../../src/frontend/src/shared/api/workspaceApi.js', import.meta.url));
  const ast = parseAst(fs.readFileSync(filename, 'utf8'), { lang: 'js' }, filename);
  const declaration = ast.body.find(node => node.type === 'ExportNamedDeclaration'
    && node.declaration?.declarations?.some(item => item.id.name === 'workspaceApi'));
  const object = declaration.declaration.declarations.find(item => item.id.name === 'workspaceApi').init;
  expect(object.properties.map(property => property.key.name).sort()).toEqual(['list', 'retry', 'source']);
});
