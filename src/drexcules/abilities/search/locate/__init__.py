"""The engine behind code search: a directory indexed as cards and chunks in a balanced search tree (`index`,
`processors`, `symbols`, `cards`, `grouping`, `tree`), searched by System 1 one card per state (`search`, steered by
`lexical`), kept fresh (`store`). Install the `walk` extra for NumPy, SciPy and NetworkX.

This is intern's `locate` package, the engine of its `decision_code` tool, copied at intern e6fce53 (18 Nov 2026) so
that the search is the same one: the tree, the cards, the questions' order, the budgets and the survivor rule are
untouched. What differs from intern's files, so a later copy can be checked against this list:

    cards, lexical, processors    identical, but for the package's name in imports
    grouping, tree    the same, and their comments (as index's and search's) name no internal repository or
                prototype: a copy made later brings those names back unless intern's files drop them too
    symbols     exposes the parser to the fast keyword search and direct lookups
    index       the project folder is `.drexcules_code` (`drexcules.names`), and SKIP_DIRS is defined here
    search      System 1's question and answer types come from `drexcules.system1.protocol`, its client from
                `abilities/search/client.py`
    trace       the client's type, as above
    store       `Store` and how a result reads (`_entries`, `_walked`, `_excerpt`) are kept; intern's tool and
                extension classes are not, since here the search is System 1's own step, not a tool of the agent's.
                Progress is an `indexing` event as a dict

To check a file: replace `drexcules.abilities.search.locate` with `intern.locate` in it and `diff` it against intern's.
"""
