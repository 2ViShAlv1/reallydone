# Third-party data

This project uses data from **tau-bench** by Sierra Research.

- Source: https://github.com/sierra-research/tau-bench
- Commit: `59a200c6d575d595120f1cb70fea53cef0632f6b`
- Licence: MIT. `scripts/download_data.py` saves the full text to `data/raw/LICENSE`.

We use only the JSON files: recorded chats between AI agents and **simulated** customers, and the
starting airline and shop records. We do not use or run any tau-bench code. The data is not stored
in this repository. The download script fetches it and checks every file against a saved SHA-256
hash.

The MIT licence asks us to keep this notice:

> MIT License
>
> Copyright (c) 2024 Sierra
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.
