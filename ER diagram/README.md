# StarApp ER diagram (interactive website)

The entity-relationship diagram of `data/starapp.db`: **53 tables, 462 columns, 68 foreign keys and 52 logical links**, drawn from the live schema.

## Open it
Double-click `index.html` (works from disk, offline, any modern browser). Optional: `python -m http.server 8080` in this folder.
Deep link to a table: `index.html#users`.

## What you can do
| | |
|:--|:--|
| **Zoom / pan** | scroll wheel, toolbar `+` / `-`, drag the background, `0` or the home button to fit everything |
| **Selection zoom** | toolbar button, then drag a rectangle |
| **Move cards** | drag a card; positions are remembered (the circular-arrow button resets them) |
| **Hover** | a card shows rows, key, who it references and who references it; a column shows type / null / links; a line shows the columns, kind, cardinality, ON DELETE and the data check |
| **Click a table** | details drawer: Columns, Relations (click to jump), Indexes, SQL; neighbours and their lines light up |
| **Search** | `/` then type a table or column name; matches are highlighted on the canvas |
| **Legend** | click a domain to hide / show it; click *Foreign key* or *Logical link* to hide that kind of line |
| **Columns** | *Keys* (primary key + every column in a relation) or *All* columns |
| **Lines** | *Smart* (default): the 37 lines inside a domain are drawn; links into the shared tables show as a tag on the column and appear when you hover the column or the card. *All*: every line. *Selected*: only the lines of the table you hover or select |
| **Download** | SVG, PNG (up to 9000 px) or the schema as JSON |

## Reading the lines
* Lines are **orthogonal** (right angles) and routed by `js/er-route.js` through the gaps between cards: they never cross a card, and parallel lines keep one lane apart. Each line has the colour of the domain of the table that holds the key.
* **Shared tables** (`users`, `performance_cycles`, `badges`, `bands`: tables that other domains point at 5+ times) would otherwise turn the picture into a hairball. A link from another domain into one of them is shown as a coloured tag on the column (`-> users`); hover the column to see that one line, or hover / select the shared table to see all of its lines.
* Solid = a **foreign key** the database enforces. Dashed = a **logical link**: an id column that points at another table but has no constraint. Every logical link was **checked against the data** (zero orphan values), see `scripts/gen_er_site.py`.
* Parent end: two bars = one, required. Bar + ring = zero or one (the column can be NULL). Child end: crow's foot = many; bar + ring = at most one (a 1:1 link).
* Badges: **PK** primary key, **FK** foreign key, **LK** logical link, **UQ** unique.

## Keep it in sync
The page shows `js/schema-data.js`, which is **generated**. After any schema change:

    python scripts/gen_er_site.py          # rewrite js/schema-data.js from data/starapp.db
    python scripts/gen_er_site.py --check  # exit 1 if it is out of date

`tests/test_er_site.py` fails when the file no longer matches the database. Table descriptions and the domain layout are in `scripts/gen_er_site.py` (`TABLE_INFO`, `DOMAINS`).

## Files
`index.html`, `css/er.css`, `js/er-app.js` (render + interaction), `js/er-layout.js` (layout), `js/er-route.js` (line router), `js/schema-data.js` (generated). `archive_29_table_mindmap/` is the earlier NotebookLM-style mind map of a different, 29-table PostgreSQL design.
