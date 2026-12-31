import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const sources = import.meta.glob<string>(['../**/*.tsx', '!../**/__tests__/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
});
const stylesheets = import.meta.glob<string>('../styles/*.css', {
  query: '?raw',
  import: 'default',
  eager: true,
});

const definedClasses = new Set(
  Object.values(stylesheets).flatMap((css) =>
    [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/\.([a-zA-Z][\w-]*)/g)].map((match) => match[1])
  )
);

/** Class names written in a `className` attribute, or in a variable or property ending in `className`. */
function usedClasses(path: string, source: string): string[] {
  const file = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];

  const collect = (node: ts.Node): void => {
    // In `status === 'Draft' ? 'a' : 'b'`, 'Draft' is a value being compared, not a class.
    if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsEqualsEqualsToken) return;
    if (ts.isStringLiteralLike(node) || ts.isTemplateHead(node) || ts.isTemplateMiddleOrTemplateTail(node)) {
      found.push(...node.text.split(/\s+/).filter(Boolean));
    }
    ts.forEachChild(node, collect);
  };

  const visit = (node: ts.Node): void => {
    const holdsClasses =
      (ts.isJsxAttribute(node) || ts.isVariableDeclaration(node) || ts.isPropertyAssignment(node)) &&
      /className$/i.test(node.name.getText(file));
    if (holdsClasses && node.initializer) collect(node.initializer);
    else ts.forEachChild(node, visit);
  };

  visit(file);
  return found;
}

describe('stylesheet', () => {
  it('finds the components and the stylesheets', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(10);
    expect(definedClasses).toContain('sr-only');
  });

  it.each(Object.entries(sources))('defines every class used in %s', (path, source) => {
    const undefinedClasses = [...new Set(usedClasses(path, source))].filter((name) => !definedClasses.has(name));
    expect(undefinedClasses).toEqual([]);
  });
});
