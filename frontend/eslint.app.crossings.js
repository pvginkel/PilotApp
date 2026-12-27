// The two rules that keep the dashboard's code and the main app's from importing each other, by the
// list in eslint.app.crossings-list.js: one over the files of src/, one over the list itself.
// eslint.app.config.js turns them on; tests/support/crossings.test.ts pins them.

import { readdirSync, statSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'

const LIST = 'eslint.app.crossings-list.js'

const WHOSE = { dashboard: "the dashboard's", main: "the main app's", shared: 'shared' }

const HOW_IT_CHANGES = `If a file's side is wrong, or the file is new, say in ${LIST} whose it is. The exceptions there only get fewer: a new crossing is not added to them.`

const messages = {
  crossing: `{{importer}} is {{whose}} and {{imported}} is {{others}}, and the two do not import each other. ${HOW_IT_CHANGES}`,
  shared: `{{importer}} is shared and {{imported}} is the dashboard's, which nothing shared imports. ${HOW_IT_CHANGES}`,
  gone: `This file no longer imports {{imported}}. Take its line out of the exceptions in ${LIST}.`,
}

const listMessages = {
  noFile: 'No file below src/ is "{{name}}". A file stands here without its .ts or .tsx, a folder with a slash at its end. Take the line out, or correct it.',
  claimedTwice: '"{{file}}" is named by "{{line}}" already. A file is named once, on one side.',
  noCrossing: '{{importer}} is {{whose}} and {{imported}} is {{others}}, which is no exception of this list. Take the line out.',
  listedTwice: 'This exception is listed already. Take one of the two out.',
}

// Which imports each list of exceptions is for, by the sides of the importer and of the imported file.
const EXCEPTIONS = {
  FROM_DASHBOARD: (importer, imported) => importer === 'dashboard' && imported === 'main',
  INTO_DASHBOARD: (importer, imported) => importer !== 'dashboard' && imported === 'dashboard',
}

const ARROW = ' -> '

/** A file as the list names it: by its path below `src`, a source without its extension. */
const nameOf = (src, path) => relative(src, path).replace(/(?:\.d)?\.tsx?$/, '')

/** Whether a line of the list names this file or, where it is a unit test, the module it is named after. */
const names = (line, file) => {
  const module = file.replace(/(?:\.(?:browser|touch))?\.(?:test|spec)$/, '')
  return line.endsWith('/') ? module.startsWith(line) : module === line
}

const sideOf = ({ DASHBOARD, SHARED }, file) => {
  const isIn = (lines) => lines.some((line) => names(line, file))
  if (isIn(DASHBOARD)) return 'dashboard'
  return isIn(SHARED) ? 'shared' : 'main'
}

const isFile = (path) => statSync(path, { throwIfNoEntry: false })?.isFile()

/** The file below `src` that an import names: undefined for a package's, and for one outside `src`. */
const importedBy = (importer, specifier, src) => {
  const path = specifier.replace(/\?.*$/, '')
  if (!/^(?:@\/|\.)/.test(path)) return undefined
  const at = path.startsWith('@/') ? join(src, path.slice(2)) : join(dirname(importer), path)
  // One that is not there, as the API's client before it is generated, goes by its path.
  const end = ['', '.ts', '.tsx', '.d.ts', '/index.ts', '/index.tsx'].find((each) => isFile(at + each)) ?? ''
  const file = nameOf(src, at + end)
  return file.startsWith('..') ? undefined : file
}

/** The text of an import's address: undefined where it is worked out as the app runs. */
const textOf = (source) => (source?.type === 'TemplateLiteral' && source.quasis.length === 1 ? source.quasis[0].value.cooked : source?.value)

/** Over a file of `src`: refuses a crossing that `list` does not have, and a line of `list` whose import is gone. */
export const crossings = (list, src) => ({
  meta: {
    type: 'problem',
    docs: { description: "Keep the dashboard's code and the main app's from importing each other." },
    schema: [],
    messages,
  },
  create(context) {
    const importer = nameOf(src, context.filename)
    const side = sideOf(list, importer)
    const start = importer + ARROW
    const listed = Object.keys(EXCEPTIONS)
      .flatMap((name) => list[name])
      .filter((line) => line.startsWith(start))
      .map((line) => line.slice(start.length))
    const found = new Set()

    return {
      // Every kind there is, `import type` and a type's import('…') among them: each has its address as `source`.
      'ImportDeclaration, ExportNamedDeclaration, ExportAllDeclaration, ImportExpression, TSImportType'({ source }) {
        const imported = importedBy(context.filename, textOf(source) ?? '', src)
        if (imported === undefined) return
        found.add(imported)
        const other = sideOf(list, imported)
        if (listed.includes(imported) || !Object.values(EXCEPTIONS).some((isOne) => isOne(side, other))) return
        const data = { importer, imported, whose: WHOSE[side], others: WHOSE[other] }
        context.report({ node: source, messageId: side === 'shared' ? 'shared' : 'crossing', data })
      },
      'Program:exit'() {
        for (const imported of listed.filter((each) => !found.has(each))) {
          context.report({ loc: { line: 1, column: 0 }, messageId: 'gone', data: { imported } })
        }
      },
    }
  },
})

/** Over the list itself: refuses a line that names nothing, that says a thing twice or that excepts no crossing. */
export const crossingsList = (src) => ({
  meta: {
    type: 'problem',
    docs: { description: 'Keep the list of the crossings true to the files it names.' },
    schema: [],
    messages: listMessages,
  },
  create: (context) => ({
    Program({ body }) {
      const lines = Object.fromEntries(
        body.flatMap(({ declaration }) => declaration?.declarations ?? []).map(({ id, init }) => [id.name, init.elements]),
      )
      const files = readdirSync(src, { recursive: true, withFileTypes: true })
        .filter((each) => each.isFile())
        .map(({ parentPath, name }) => nameOf(src, join(parentPath, name)))

      const claimed = new Map()
      for (const node of [...lines.DASHBOARD, ...lines.SHARED]) {
        const line = node.value
        const named = files.filter((file) => names(line, file))
        if (named.length === 0) context.report({ node, messageId: 'noFile', data: { name: line } })
        const file = named.find((each) => claimed.has(each))
        if (file) context.report({ node, messageId: 'claimedTwice', data: { file, line: claimed.get(file) } })
        for (const each of named) claimed.set(each, line)
      }

      const sides = { DASHBOARD: lines.DASHBOARD.map(({ value }) => value), SHARED: lines.SHARED.map(({ value }) => value) }
      const listed = new Set()
      for (const [name, isOne] of Object.entries(EXCEPTIONS)) {
        for (const node of lines[name]) {
          const [importer, imported = ''] = node.value.split(ARROW)
          const absent = [importer, imported].find((file) => !files.includes(file))
          const [side, other] = [sideOf(sides, importer), sideOf(sides, imported)]
          if (absent !== undefined) {
            context.report({ node, messageId: 'noFile', data: { name: absent } })
          } else if (!isOne(side, other)) {
            context.report({ node, messageId: 'noCrossing', data: { importer, imported, whose: WHOSE[side], others: WHOSE[other] } })
          }
          if (listed.has(node.value)) context.report({ node, messageId: 'listedTwice' })
          listed.add(node.value)
        }
      }
    },
  }),
})
