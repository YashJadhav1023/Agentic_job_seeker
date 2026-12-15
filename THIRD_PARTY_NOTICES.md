# Third-party notices

## log-apply

- Source: https://github.com/deepmroot/log-apply
- License: MIT
- Used in: `backend/hub/ats/` (`__init__.py`, `kit.py`, `workday.py`, `greenhouse.py`, `onepage.py`). The ATS-specific
  page logic (Workday wizard widgets, Greenhouse security-code step, Lever/Ashby pickers) was ported from
  `src/fillers/workday.mjs`, `kit.mjs`, `greenhouse.mjs` and `forms.mjs` to Python Playwright. Answers come from this
  project's own decision code, not from log-apply's rule files.

```
MIT License

Copyright (c) 2026 ListeningKit

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Morrow

- Source: https://github.com/GuptaSoujanya/Morrow (`naukri_bot/chatbot.py`)
- License: MIT, Copyright (c) 2026 Morrow contributors (full text as in the MIT License above)
- Used in: `backend/hub/naukri_questions.py`. The CSS selectors and page facts for Naukri's screening-question chat
  drawer (drawer container, bot / user messages, contenteditable text area, radio and checkbox containers and labels,
  the Save control and its disabled wrapper, the 180 s drawer budget) were taken from it. The Playwright code is new;
  answers come from this project's own decision code.

## naukri-job-apply-ai

- Source: https://github.com/Hemanth-kumar-N-arya/naukri-job-apply-ai (`naukri_apply.py`)
- License: MIT, Copyright (c) 2026 (full text as in the MIT License above)
- Used in: `backend/hub/naukri_questions.py`. Page facts reused: the Save control is a `div.sendMsg` inside a
  `[id^="sendMsg__"]` wrapper that carries `disabled`, a `chatbot_Overlay` covers it (so it is clicked from JS), the
  `.chatbot_Chip` / `.chipItem` chips, and Naukri's `Applied to "<job title>"` success text.
