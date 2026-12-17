# Character sheet layout (for sheet linking)

Sheet linking is optional. Without it every command still works with typed numbers.
With it, the bot **reads** (never writes) these cells from a Google Sheet.
If your sheet is laid out differently, edit `RANGES` in `sheets.py`.

Easiest start: [copy the ready-made template](https://docs.google.com/spreadsheets/d/1nkFgSEZs7DZdu7TAjrEPhBXdVoijD2_ILg-xTYSGqPg/copy), which already uses these cells.

| What | Cell(s) |
|---|---|
| Name / Handle | `Chargen!C2` / `Chargen!C3` |
| Role / Role Ability Rank | `Chargen!I2` / `Chargen!L2` |
| 2nd / 3rd Role + Rank | `'Role Abilities'!C31,K31` and `C59,K59` |
| Skills (name, …, BASE) | `Skills!B3:H62` (left) and `Skills!J3:P62` (right); BASE = 7th column |
| Weapons (name, To Hit, Damage) | `Stats!D27:F34` |
| Current HP / "out of N" max HP | `Stats!F15` / `Stats!F17` |
| Initiative bonus | `Stats!K15` |
| Head SP / Body SP | `Stats!O16` / `Stats!O18` |
| Death Save / base penalty | `Stats!K21` / `Stats!L21` |
