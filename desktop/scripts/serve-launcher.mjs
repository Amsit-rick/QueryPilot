import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {resolve,sep,extname} from 'node:path'
const root = fileURLToPath(new URL('../launcher/', import.meta.url))
const types = {'.html':'text/html; charset=utf-8','.css':'text/css','.mjs':'text/javascript'}
createServer(async(req,res)=>{
  try {
    const pathname = decodeURIComponent(new URL(req.url,'http://localhost').pathname)
    const target = resolve(root,'.'+(pathname==='/'?'/index.html':pathname))
    if (!target.startsWith(root.endsWith(sep)?root:root+sep) || !types[extname(target)]) throw new Error('not found')
    res.writeHead(200,{'Content-Type':types[extname(target)]})
    res.end(await readFile(target))
  } catch { res.writeHead(404);res.end('Not found') }
}).listen(17843,'127.0.0.1',()=>process.stdout.write('Launcher preview: http://127.0.0.1:17843\n'))
