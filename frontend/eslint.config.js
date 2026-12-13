// G15: services/live tidak boleh bergantung pada data demo atau acak (G7). Flat config ESLint 9 (CommonJS).
// Awalan `**/` wajib: pola `files` dibaca relatif terhadap cwd, jadi harus cocok dari frontend/ maupun akar repo.
module.exports = [
  {
    files: ["**/src/prototype/services/live/**/*.js"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "**/services/demo/**",
                "**/store",
                "**/useStore",
                "**/fixtures/**",
                "../store",
                "../useStore",
              ],
              message: "services/live tidak boleh memakai data demo (G15)",
            },
          ],
        },
      ],
      "no-restricted-properties": [
        "error",
        { object: "Math", property: "random", message: "Math.random dilarang (G7)" },
      ],
    },
  },
];
