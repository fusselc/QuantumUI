export type DiffLineType = 'unchanged' | 'added' | 'removed';

export interface DiffLine {
  type: DiffLineType;
  content: string;
  oldLineNumber: number | null;
  newLineNumber: number | null;
}

export interface LineDiffResult {
  lines: DiffLine[];
  addedCount: number;
  removedCount: number;
  unchangedCount: number;
  hasChanges: boolean;
}

export function splitCodeLines(code: string): string[] {
  if (code.length === 0) {
    return [];
  }
  const normalized = code.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  const trimmed = normalized.endsWith('\n') ? normalized.slice(0, -1) : normalized;
  if (trimmed.length === 0) {
    return [];
  }
  return trimmed.split('\n');
}

export function computeLineDiff(baseCode: string, compareCode: string): LineDiffResult {
  const oldLines = splitCodeLines(baseCode);
  const newLines = splitCodeLines(compareCode);

  let prefixLen = 0;
  const minLen = Math.min(oldLines.length, newLines.length);
  while (prefixLen < minLen && oldLines[prefixLen] === newLines[prefixLen]) {
    prefixLen += 1;
  }

  let suffixLen = 0;
  while (
    suffixLen < minLen - prefixLen &&
    oldLines[oldLines.length - 1 - suffixLen] === newLines[newLines.length - 1 - suffixLen]
  ) {
    suffixLen += 1;
  }

  const oldMid = oldLines.slice(prefixLen, oldLines.length - suffixLen);
  const newMid = newLines.slice(prefixLen, newLines.length - suffixLen);

  const m = oldMid.length;
  const n = newMid.length;
  const cols = n + 1;
  const dp = new Uint32Array((m + 1) * cols);

  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      if (oldMid[i] === newMid[j]) {
        dp[i * cols + j] = dp[(i + 1) * cols + (j + 1)] + 1;
      } else {
        const down = dp[(i + 1) * cols + j];
        const right = dp[i * cols + (j + 1)];
        dp[i * cols + j] = down >= right ? down : right;
      }
    }
  }

  const rawEntries: Array<{ type: DiffLineType; content: string }> = [];

  for (let i = 0; i < prefixLen; i += 1) {
    rawEntries.push({ type: 'unchanged', content: oldLines[i] });
  }

  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (oldMid[i] === newMid[j]) {
      rawEntries.push({ type: 'unchanged', content: oldMid[i] });
      i += 1;
      j += 1;
    } else if (dp[(i + 1) * cols + j] >= dp[i * cols + (j + 1)]) {
      rawEntries.push({ type: 'removed', content: oldMid[i] });
      i += 1;
    } else {
      rawEntries.push({ type: 'added', content: newMid[j] });
      j += 1;
    }
  }

  while (i < m) {
    rawEntries.push({ type: 'removed', content: oldMid[i] });
    i += 1;
  }

  while (j < n) {
    rawEntries.push({ type: 'added', content: newMid[j] });
    j += 1;
  }

  for (let k = oldLines.length - suffixLen; k < oldLines.length; k += 1) {
    rawEntries.push({ type: 'unchanged', content: oldLines[k] });
  }

  let oldLineNum = 1;
  let newLineNum = 1;
  let addedCount = 0;
  let removedCount = 0;
  let unchangedCount = 0;

  const lines: DiffLine[] = rawEntries.map((entry) => {
    if (entry.type === 'added') {
      addedCount += 1;
      const line: DiffLine = {
        type: 'added',
        content: entry.content,
        oldLineNumber: null,
        newLineNumber: newLineNum,
      };
      newLineNum += 1;
      return line;
    }
    if (entry.type === 'removed') {
      removedCount += 1;
      const line: DiffLine = {
        type: 'removed',
        content: entry.content,
        oldLineNumber: oldLineNum,
        newLineNumber: null,
      };
      oldLineNum += 1;
      return line;
    }
    unchangedCount += 1;
    const line: DiffLine = {
      type: 'unchanged',
      content: entry.content,
      oldLineNumber: oldLineNum,
      newLineNumber: newLineNum,
    };
    oldLineNum += 1;
    newLineNum += 1;
    return line;
  });

  return {
    lines,
    addedCount,
    removedCount,
    unchangedCount,
    hasChanges: addedCount > 0 || removedCount > 0,
  };
}

export function formatDiffSummary(
  diff: Pick<LineDiffResult, 'addedCount' | 'removedCount' | 'hasChanges'>
): string {
  if (!diff.hasChanges) {
    return 'No changes between these versions';
  }
  const addedLabel = diff.addedCount === 1 ? 'line' : 'lines';
  const removedLabel = diff.removedCount === 1 ? 'line' : 'lines';
  return `+${diff.addedCount} ${addedLabel} added, -${diff.removedCount} ${removedLabel} removed`;
}
