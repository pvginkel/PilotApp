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

    const definitionOf = (identifier) =>
      sourceCode.getScope(identifier).references.find((each) => each.identifier === identifier)?.resolved?.defs[0]

    /** When a call of this declares a test, by where its name comes from: undefined where it is not Playwright's `test`. */
    const declares = (node) => {
      if (node.type === 'Identifier') {
        const { type, node: from } = definitionOf(node) ?? {}
        const made = type === 'Variable' && from.id.type === 'Identifier' && from.init && declares(from.init)
        if (made) return made
        // A parameter of the name is a helper's `test`, or a check it calls `test`.
        if (type === 'Parameter') return node.name === 'test' ? GIVEN_A_TEST : undefined
        return TESTS.has(from?.imported?.name ?? node.name) ? ALWAYS : undefined
      }
      if (node.type === 'MemberExpression') {
        const of = declares(node.object)
        if (of && node.property.name === 'only') return ALWAYS
        return of && ['skip', 'fixme', 'fail'].includes(node.property.name) ? GIVEN_A_TEST : undefined
      }
      if (node.type === 'ConditionalExpression') return declares(node.consequent) ?? declares(node.alternate)
      const extended = node.type === 'CallExpression' && node.callee.type === 'MemberExpression' && node.callee.property.name === 'extend'
      return extended && declares(node.callee.object) ? ALWAYS : undefined
    }

    const holdsFunction = (node) => {
      if (node.type !== 'Identifier') return ['ArrowFunctionExpression', 'FunctionExpression'].includes(node.type)
      const { type, node: from } = definitionOf(node) ?? {}
      return type === 'FunctionName' || Boolean(type === 'Variable' && from.init && holdsFunction(from.init))
    }

    /** Whether these are a title, its details if any, and a body, and not a condition and why. */
    const areATest = (given) => given.length === 3 || (given.length === 2 && holdsFunction(given[1]))

    return {
      CallExpression(node) {
        const { callee, arguments: given } = node
        const what = declares(callee)
        if (!what || (what === GIVEN_A_TEST && !areATest(given))) return

        const refuse = (messageId, found) => context.report({ node: callee, messageId, data: { reasons, found } })
        const tags = given.some(({ type }) => type === 'SpreadElement') ? null : tagsOf(given.length > 2 ? given[1] : undefined)
        if (!tags) return refuse('unreadable')
        const unknown = tags.filter((tag) => !REASONS.has(tag) && tag !== HARNESS && !OTHERS.includes(tag))
        if (unknown.length > 0) return refuse('unknown', unknown.join(', '))
        if (tags.includes(HARNESS) && !ofTheSuite) return refuse('harness')
        const named = tags.filter((tag) => !OTHERS.includes(tag))
        if (named.length !== 1) return refuse(named.length === 0 ? 'none' : 'several', named.join(', '))
      },
    }
  },
}
