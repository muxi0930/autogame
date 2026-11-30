// Inline one frozen evidence sample into each independently designed preview.
import { readFile, writeFile } from 'node:fs/promises';

const data = JSON.parse(await readFile(new URL('./preview-data.json', import.meta.url), 'utf8'));
const inline = JSON.stringify(data).replaceAll('<', '\\u003c');
for (const direction of [1]) {
  const source = await readFile(new URL(`./src/dir-${direction}.html`, import.meta.url), 'utf8');
  const marker = '/*__PREVIEW_DATA__*/null';
  if (!source.includes(marker)) throw new Error(`方向 ${direction} 缺少数据占位标记`);
  await writeFile(new URL(`./design-demos/dir-${direction}.html`, import.meta.url), source.replace(marker, () => inline));
  console.log(`已生成 design-demos/dir-${direction}.html`);
}
