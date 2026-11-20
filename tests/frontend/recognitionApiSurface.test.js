import fs from 'node:fs';
import { createRequire } from 'node:module';
import { URL as NodeURL, fileURLToPath, pathToFileURL } from 'node:url';
import { expect, it } from 'vitest';

const require = createRequire(new NodeURL('../../src/frontend/package.json', import.meta.url));
const { parseAst } = await import(pathToFileURL(require.resolve('rolldown/parseAst')).href);

it('keeps active legacy contracts and the existing v2 document contracts', () => {
  const filename = fileURLToPath(new NodeURL('../../src/frontend/src/shared/api/recognitionApi.js', import.meta.url));
  const ast = parseAst(fs.readFileSync(filename, 'utf8'), { lang: 'js' }, filename);
  const declaration = ast.body.find(node => node.type === 'ExportNamedDeclaration'
    && node.declaration?.declarations?.some(item => item.id.name === 'recognitionApi'));
  const object = declaration.declaration.declarations.find(item => item.id.name === 'recognitionApi').init.arguments[0];
  expect(object.properties.map(property => property.key.name).sort()).toEqual([
    'loadRecognitionVersions', 'previewErasure', 'eraseRecognition', 'loadWorkbench',
    'loadSourcePolicy', 'saveSourcePolicy', 'splitRecognition', 'mergeRecognitions',
    'listRestructureProposals', 'reviewRestructureProposal', 'listRelationProposals',
    'loadDocument', 'saveDocument', 'restoreDocument', 'loadConstraints', 'saveConstraint', 'testSettings',
  ].sort());
});
