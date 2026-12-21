# Plus Jakarta Sans

Licensed under the SIL Open Font License 1.1 (`OFL.txt`, copied unchanged from
the source). Copyright 2020 The Plus Jakarta Sans Project Authors
(https://github.com/tokotype/PlusJakartaSans).

Source: `ofl/plusjakartasans/PlusJakartaSans[wght].ttf` from
https://github.com/google/fonts (the only upright file published there is the
variable font). Flutter does not map `FontWeight` onto a variable font's `wght`
axis, so the five weights the NextRole design uses were instantiated as static
fonts with fontTools:

```python
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
for w, n in {400: 'Regular', 500: 'Medium', 600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold'}.items():
    f = instancer.instantiateVariableFont(TTFont('PlusJakartaSans[wght].ttf'), {'wght': w}, updateFontNames=True)
    f.save(f'PlusJakartaSans-{n}.ttf')
```
