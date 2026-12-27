// The rule that every Playwright test has a tag that names its reason to be one (D408;
// the root's docs/change-discipline.md, "A behaviour is proven at the lowest layer that can show it").
// eslint.app.config.js turns it on; tests/support/reason-tag.test.ts pins it.

const REASONS = new Map([
  ['@wire', 'a round trip to the server'],
  ['@live', 'a live update'],
  ['@flow', "a journey over screens or the browser's history"],
  ['@auth', 'sign-in and roles'],
  ['@persist', 'state that survives a reload'],
  ['@platform', 'the service worker, a push, the page as it is served'],
  ['@build', 'the production build'],
  ['@cache', 'the query cache against the real API'],
])

// The suite's own tests, which need its database, backend, fixtures or browser and prove nothing of the app.
const HARNESS = '@harness'
const HARNESS_FILES = /(?:^|\/)tests\/(?:infrastructure\/|work\/harness\.spec\.ts$)/

// What a test may have beside its reason.
const OTHERS = ['@core', '@preview', '@slow']

const AS_LITERALS = "{ tag: '@wire' }, or { tag: ['@core', '@wire'] } beside another"
const ELSE_A_UNIT_TEST = "A test that none of them fits is a unit test (docs/unit-tests.md, and the root's docs/change-discipline.md)."

const messages = {
  none: `This test has no tag that says why it is in Playwright. Put the one that fits on the test itself, ${AS_LITERALS}: {{reasons}}. ${ELSE_A_UNIT_TEST}`,
  several: `This test has more than one reason, {{found}}. Keep the one without which it would be a unit test: {{reasons}}.`,
  unknown: `{{found}} is no tag of this suite's. A test has one reason, {{reasons}}, and beside it ${OTHERS.join(', ')} where it is that too.`,
  harness: `${HARNESS} is for the suite's own tests, in tests/infrastructure/ and tests/work/harness.spec.ts. Give this one its reason: {{reasons}}. ${ELSE_A_UNIT_TEST}`,
  unreadable: `Lint cannot read this test's tags. Write them on the test as literals, ${AS_LITERALS}, one reason among them: {{reasons}}.`,
}

// The names tests/support exports Playwright's `test` under.
const TESTS = new Set(['test', 'infrastructureFixtures'])

// When a call of `test` or of its skip, only and the like declares a test: always, or where it is given one.
const ALWAYS = 'always'
const GIVEN_A_TEST = 'given a test'

const isText = (node) => node?.type === 'Literal' && typeof node.value === 'string'

/** The tags a test's details give it, or null where they do not stand there to be read. */
const tagsOf = (details) => {
  if (!details) return []
  if (details.type !== 'ObjectExpression') return null
  if (details.properties.some((each) => each.type === 'SpreadElement' || each.computed)) return null
  const given = details.properties.find(({ key }) => (key.name ?? key.value) === 'tag')?.value
  if (!given) return []
  const tags = given.type === 'ArrayExpression' ? given.elements : [given]
  return tags.every(isText) ? tags.map(({ value }) => value) : null
}

/** What defines a name, as the scope it stands in resolves it. */
const definitionOf = (sourceCode, identifier) =>
  sourceCode.getScope(identifier).references.find((each) => each.identifier === identifier)?.resolved?.defs[0]

/** When a call of this declares a test, by where its name comes from: undefined where it is not Playwright's `test`. */
const declares = (sourceCode, node) => {
  if (node.type === 'Identifier') {
    const { type, node: from } = definitionOf(sourceCode, node) ?? {}
    const made = type === 'Variable' && from.id.type === 'Identifier' && from.init && declares(sourceCode, from.init)
    if (made) return made
    // A parameter of the name is a helper's `test`, or a check it calls `test`.
    if (type === 'Parameter') return node.name === 'test' ? GIVEN_A_TEST : undefined
    return TESTS.has(from?.imported?.name ?? node.name) ? ALWAYS : undefined
  }
  if (node.type === 'MemberExpression') {
    const of = declares(sourceCode, node.object)
    if (of && node.property.name === 'only') return ALWAYS
    return of && ['skip', 'fixme', 'fail'].includes(node.property.name) ? GIVEN_A_TEST : undefined
  }
  if (node.type === 'ConditionalExpression') return declares(sourceCode, node.consequent) ?? declares(sourceCode, node.alternate)
  const extended = node.type === 'CallExpression' && node.callee.type === 'MemberExpression' && node.callee.property.name === 'extend'
  return extended && declares(sourceCode, node.callee.object) ? ALWAYS : undefined
}

/** Whether this is a function, written there or by its name. */
const holdsFunction = (sourceCode, node) => {
  if (node.type !== 'Identifier') return ['ArrowFunctionExpression', 'FunctionExpression'].includes(node.type)
  const { type, node: from } = definitionOf(sourceCode, node) ?? {}
  return type === 'FunctionName' || Boolean(type === 'Variable' && from.init && holdsFunction(sourceCode, from.init))
}

/** Whether these are a title, its details if any, and a body, and not a condition and why. */
const areATest = (sourceCode, given) => given.length === 3 || (given.length === 2 && holdsFunction(sourceCode, given[1]))

/** What is wrong with the tags of a test given these: a message and the tags it names, or undefined where nothing is. */
const faultOf = (given, ofTheSuite) => {
  const tags = given.some(({ type }) => type === 'SpreadElement') ? null : tagsOf(given.length > 2 ? given[1] : undefined)
  if (!tags) return { messageId: 'unreadable' }
  const unknown = tags.filter((tag) => !REASONS.has(tag) && tag !== HARNESS && !OTHERS.includes(tag))
  if (unknown.length > 0) return { messageId: 'unknown', found: unknown.join(', ') }
  if (tags.includes(HARNESS) && !ofTheSuite) return { messageId: 'harness' }
  const named = tags.filter((tag) => !OTHERS.includes(tag))
  return named.length === 1 ? undefined : { messageId: named.length === 0 ? 'none' : 'several', found: named.join(', ') }
}

export default {
  meta: {
    type: 'problem',
    docs: { description: 'Require a tag that names its reason on every Playwright test.' },
    schema: [],
    messages,
  },
  create(context) {
    const { sourceCode } = context
    const ofTheSuite = HARNESS_FILES.test(context.filename)
    const possible = [...REASONS, ...(ofTheSuite ? [[HARNESS, 'a test of the suite itself']] : [])]
    const reasons = possible.map(([tag, what]) => `${tag} (${what})`).join(', ')

    return {
      CallExpression(node) {
        const { callee, arguments: given } = node
        const what = declares(sourceCode, callee)
        if (!what || (what === GIVEN_A_TEST && !areATest(sourceCode, given))) return

        const fault = faultOf(given, ofTheSuite)
        if (fault) context.report({ node: callee, messageId: fault.messageId, data: { reasons, found: fault.found } })
      },
    }
  },
}
