# Third-party notices

Stareys is not affiliated with WhatsApp or Meta. Stareys includes or adapts the
following third-party components. Their license notices apply to those
components.

## PyLeys (bundled engine)

Stareys bundles PyLeys as `stareys/_engine/`. It is the pure-Python WhatsApp Web
Multi-Device protocol engine behind the Stareys client.
Source: https://github.com/Elang-elang/PyLeys
Version: 0.1.5b5 (commit 3be8190). License: MIT.
The full license text is in `licenses/PyLeys-LICENSE.txt`.

```
MIT License

Copyright (c) 2026 Elang Muhammad
```

PyLeys is inspired by Baileys (MIT, https://github.com/WhiskeySockets/Baileys);
its generated protobuf definitions come from the Baileys `WAProto.proto`.

## aiowapy (adapted tests and fixtures)

`tests/adopted_aiowapy/` contains tests and reference fixtures adapted from the
aiowapy project. They test the bundled engine's WABinary codec, Curve25519
signatures, and standard crypto vectors.
Source: https://github.com/aiowapy/aiowapy
Version: 0.4.0 (commit 1fc3967). License: MIT.
The full license text is in `licenses/aiowapy-LICENSE.txt`.

## Runtime dependencies

Stareys depends on `cryptography`, `protobuf` (`google.protobuf`), and
`websockets`. These packages are installed separately by pip and keep their own
licenses (`Apache-2.0`/`BSD-3-Clause` for cryptography, `BSD-3-Clause` for
protobuf, and `BSD-3-Clause` for websockets). They are not copied into this
repository.

## Stareys

Stareys itself is MIT-licensed; see `LICENSE`.
