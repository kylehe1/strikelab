// Turns a finished replay folder into the site's /demo page: node demo.js ../outputs/site-demo
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'

const from = process.argv[2], to = new URL('public/demo/', import.meta.url)
let page = readFileSync(`${from}/index.html`, 'utf8')
const swap = (old, text) => {
  if (!page.includes(old)) throw new Error(`The replay page has no ${old}`)
  page = page.replaceAll(old, text)
}
swap('src="replay.mp4"', 'src="/demo/replay.mp4"')
swap('<p><a href="replay.mp4">MP4</a> · <a href="frames.csv">Frame CSV</a> · <a href="run.json">Run details</a></p>', '')
swap('<span class="brand">strikelab</span>', '<a class="brand" href="/">strikelab</a>')
swap('<main>', `<p style="padding:12px 20px;margin:0;background:#1f6b3a;color:#fff">This is an example, made by StrikeLab from a real phone video. <a href="/" style="color:inherit">Try it with your own kick →</a></p>
<main>`)
mkdirSync(to, { recursive: true })
writeFileSync(new URL('index.html', to), page)
copyFileSync(`${from}/replay.mp4`, new URL('replay.mp4', to))
