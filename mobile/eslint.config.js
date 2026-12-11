// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');

module.exports = defineConfig([
  expoConfig,
  {
    ignores: ['dist/*'],
  },
  {
    // SDK 58 ile gelen React Compiler kuralları. İhlal eden bileşeni derleyici yalnızca
    // optimize etmeden bırakır, davranış değişmez. Mevcut kod (özellikle kayıt ekranındaki
    // ref kullanımı) gerçek cihazda denenerek adım adım düzeltilene kadar uyarı olarak kalır.
    rules: {
      'react-hooks/refs': 'warn',
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/immutability': 'warn',
      'react-hooks/purity': 'warn',
    },
  },
]);
