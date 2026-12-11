// So khớp từ (LCS) giữa câu sai và câu đúng: đánh dấu các từ của câu đúng không có trong câu sai (chỗ sửa).
export function diffWords(wrong: string, right: string): { text: string; changed: boolean }[] {
  const a = wrong.split(/\s+/).filter(Boolean), b = right.split(/\s+/).filter(Boolean);
  const dp = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out: { text: string; changed: boolean }[] = [];
  let i = 0, j = 0;
  while (j < b.length) {
    if (i < a.length && a[i] === b[j]) { out.push({ text: b[j], changed: false }); i++; j++; }
    else if (i < a.length && dp[i + 1][j] >= dp[i][j + 1]) i++;
    else { out.push({ text: b[j], changed: true }); j++; }
  }
  return out;
}
