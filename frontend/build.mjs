import { build, transform } from 'esbuild'
import { compile } from '@tailwindcss/node'
import { readFile, writeFile, readdir } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const base = dirname(fileURLToPath(import.meta.url))
const source = resolve(base, 'src')
const target = resolve(base, '../static')
await build({
  entryPoints: [resolve(source, 'workspace.tsx')], outfile: resolve(target, 'shadcn.js'),
  plugins: [{
    name: 'csp-dialog-scroll-lock',
    setup(build) {
      // Radix delegates scrollbar locking to a component that injects inline CSS.
      // Keep its interaction/focus handling and apply the lock from our stylesheet.
      build.onResolve({filter: /^react-remove-scroll-bar$/}, () => ({
        path: resolve(source, 'dialog-scroll-lock.tsx'),
      }))
    },
  }],
  bundle: true, minify: true, jsx: 'automatic', legalComments: 'inline',
  target: 'es2020', define: { 'process.env.NODE_ENV': '"production"' },
})
const css = await readFile(resolve(source, 'workspace.css'), 'utf8')
const compiler = await compile(css, { base, onDependency() {} })
const tokens = new Set()
for (const name of await readdir(resolve(source, 'ui'))) {
  if (!name.endsWith('.tsx')) continue
  const content = await readFile(resolve(source, 'ui', name), 'utf8')
  for (const [, literal] of content.matchAll(/"([^"\n]+)"/g))
    for (const token of literal.split(/\s+/)) tokens.add(token)
}
const {code} = await transform(compiler.build([...tokens]), {loader: 'css', minify: true})
await writeFile(resolve(target, 'shadcn.css'), code)
