import js from '@eslint/js'
import globals from 'globals'

export default [
  { ignores: ['build/', 'public/', 'node_modules/'] },
  { files: ['**/*.{js,jsx,cjs}'] }, // without it ESLint reads .js alone
  js.configs.recommended,
  {
    languageOptions: { globals: globals.browser, parserOptions: { ecmaFeatures: { jsx: true } } },
    rules: {
      'no-console': ['error', { allow: ['warn', 'error'] }],
      'no-unused-vars': ['error', { args: 'none' }],
      'no-empty': ['error', { allowEmptyCatch: true }],
    },
  },
  { files: ['**/*.test.{js,jsx}', 'src/setupTests.js'], languageOptions: { globals: { ...globals.vitest, ...globals.node } } },
  { files: ['scripts/**'], languageOptions: { globals: globals.node }, rules: { 'no-console': 'off' } },
  { files: ['**/*.cjs'], languageOptions: { sourceType: 'commonjs' } },
]
