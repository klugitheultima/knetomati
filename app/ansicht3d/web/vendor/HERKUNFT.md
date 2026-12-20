# Herkunft der three.js-Dateien

- Bibliothek: three.js (MIT, siehe `LICENSE` in diesem Ordner)
- Version: 0.187.0 (aktuelle Version laut npm-Registry, `latest`)
- Quelle: https://registry.npmjs.org/three/-/three-0.187.0.tgz
- Tarball-sha256: ff540832ded0cfe919764d24a3d88f3e2a05f23303f876423e4f893841e90728
- LICENSE-sha256: 8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc
- Datum: 2026-12-19
- Hinweis: Diese Version liefert kein `three.module.min.js`; verwendet werden die unminifizierten `three.module.js` und `three.core.js` aus `build/`.

## Dateien (sha256)

| Datei | sha256 |
|---|---|
| three.module.js | 104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341 |
| three.core.js | 613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578 |
| addons/loaders/GLTFLoader.js | 532ac726e120039acbcd6cf54328c57acbf7b438176afaa6951257126d11bff1 |
| addons/controls/OrbitControls.js | e7fca2fe9e7670a828af9b28084669a5909445b7f36f1f26cee9bf8f2961c32c |
| addons/utils/BufferGeometryUtils.js | 7bda2a8ba836b2bcf67cb938d4b9e1bb5d1b1bc616817103ed858c0b58296ce7 |
| addons/utils/SkeletonUtils.js | b1632a703206c3d830de9fcbe515696770d04b71a15ee6b50afa6d2c3298c86f |

## Importe

- `three.module.js` importiert `./three.core.js` (relativ, liegt daneben).
- Die Addons importieren das Paket `'three'` als Bare-Specifier. Im HTML muss deshalb eine Import-Map stehen, z. B.
  `{"imports": {"three": "./three.module.js"}}`. Die Addons selbst liegen unter `addons/` und binden
  ihre Abhängigkeiten relativ (`../utils/...`) ein, die Pfade stimmen.
