// 사용: node analysis/tools/pdf.js <입력.html> <출력.pdf> "<꼬리말>"
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const [inp, out, foot] = process.argv.slice(2);
  const b = await chromium.launch(); const pg = await b.newPage();
  await pg.goto('file://' + path.resolve(inp)); await pg.waitForTimeout(400);
  await pg.pdf({ path: out, format: 'A4', printBackground: true,
    margin: { top: '16mm', bottom: '16mm', left: '14mm', right: '14mm' }, displayHeaderFooter: true, headerTemplate: '<div></div>',
    footerTemplate: `<div style="font-size:8px;width:100%;text-align:center;color:#888">${foot || ''} · <span class="pageNumber"></span>/<span class="totalPages"></span></div>` });
  await b.close();
})();
