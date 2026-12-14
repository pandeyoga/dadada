// G15: kode live (klien `services/live`, layar `surfaces/live`, hook `lib/useLive.js`) tidak boleh bergantung
// pada data demo atau acak (G7). Flat config ESLint 9 (CommonJS).
// Awalan `**/` wajib: pola `files` dibaca relatif terhadap cwd, jadi harus cocok dari frontend/ maupun akar repo.
module.exports = [
  {
    files: [
      "**/src/prototype/services/live/**/*.js",
      "**/src/prototype/surfaces/live/**/*.js",
      "**/src/prototype/lib/useLive.js",
    ],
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
              message: "kode live tidak boleh memakai data demo (G15)",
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
