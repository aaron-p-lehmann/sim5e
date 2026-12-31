# Coding style

How Joseph wants code written and reviewed, in this repo and in his other projects. Every rule
here is one he stated himself.
The first part holds for any language; the Python part adds what's specific to Python.

## Any language

### Readable first

- Write code Joseph can read, review and change himself: "The goal is so I can read it, both to
  provide you with better reviews and so I can branch and code myself, if necessary."
- No single-letter names, for variables, parameters or attributes. "Letters for variable names are
  almost always a code smell." The one near-exception is an index into an array, "although in that
  case you probably want to be iterating over the iterable directly."
- Use English words in names, not abbreviations or acronyms: "Abbreviations and acronyms can also
  be difficult to read, and any sensible editor has tab complete." The exception is an
  abbreviation that is itself the technical term, like HTTP, URL and SQL (`http`, `url`, `sql`):
  "I'm fine with you using abbreviations that are technical terms." Abbreviations made up for the
  code, like `cnt` or `usr`, stay spelled out.
- One statement per line, so each line does one thing and a diff shows exactly what changed, and
  because more than one on a line is "hard for me to read". "Definitely disallow a; b." A one-line
  `if x: y` is a judgment call that "usually should be split", depending on how complex the
  condition and the result are; one that stays is marked so the linters accept it.
- Lines up to 100 characters, because names are full English words with no abbreviations, and
  they need the room.
- Clear function names. Whether a helper needs a docstring "depends on how complex they are": the
  more arguments it takes, the more branches it has and the more other functions it calls, the
  more likely it needs one. A tiny helper whose name says what it does needs none. When unsure,
  ask on the pull request.
- A docstring says what each argument is for: how it's used and why. A type hint "only tells
  *what* the variable is, not *how* it is used or *why*." The arguments go under an `Arguments:`
  heading, one indented entry each: the name, a colon and what it's for. That way every docstring
  looks the same.
- Name a class that holds several of something `...Collection`, like `OrderCollection` for several
  `Order`s, so the plural stays free for talking about more than one: "Calling this
  "DamageChanges" makes talking about more than one DamageChange awkward."
- Name a function that checks something like the question an `if` asks, "to make it clear that
  this is a checker": `should_` for a choice (`if self.should_retry():`) and `is_` for a fact
  (`is_empty`, `is_expired`).
- Be explicit rather than clever: for example, test labels written out on each test file, not
  looked up through a dict-based alias, so you can see a test's labels where the test is, without
  looking anything up.
- A function that runs a sequence of steps calls them in order, top to bottom, so the whole order
  can be read in one place: "Not gonna lie, your code is confusing... I'm dancing all over trying
  to figure out when the dice actually get rolled."
- "Dead code is bad code."
- Give a function one return: "You should also try to only have one return in a function." A
  chain of cases is an `if`/`elif`/`else` that sets one value, returned once at the end.
  Guard clauses that return early are out too: "This should be a single positive case." Join the
  conditions with `and` in one `if` that does the work.
- "Use exceptions to handle exceptional cases." When a lookup usually succeeds, try it and handle
  the exception rather than checking first. Check first only when failing is expected to be
  common: "Unless we expect the listener to not be in the initiative list regularly, you should be
  using try/catch here."

### Don't repeat yourself

- A fact lives in one place. Don't restate in a comment or a data file what the code or a document
  already says: "Putting it here is a DRY violation and is asking for bitrot." A data file's note
  holds only what the file is and the document it comes from.

### Documents

- Each module keeps its own design docs in its own `docs/design/` folder, so they go with it if it's
  split out. Links between docs go the same way imports do: a doc links only to docs in modules its
  code may import from, so a module's docs still read whole without the modules that use it.

### Linters and formatters

- Lint the code and the data files with linters, not with tests: "This should not be part of the
  automated tests. We should run a linter on our json and python files." A lint failure isn't a
  broken feature, so the tests stay about behavior. Kept apart, either can run alone: "It also
  makes it easy just to run the linter, if that's all I'm interested in, or to run the tests
  without the linter." And "a linter is 3rd party software, there's no reason for me to test it."
- Never turn a check off globally: "Somewhere or other there will almost always be a situation
  where the check would be useful." Allow an exception on the line or block where it applies, but
  think very carefully before you do, even for one line, because a complaint from a linter or mypy
  usually points at code to fix: "if you think disabling the rule is a solution, you might have
  some bad code."
- No autoformatter as a standing tool: "I don't like running autoformatters as a general thing."
  An autoformatter can't make the judgment calls, like a one-line `if`, that are made by hand. One
  run to clean up existing code is fine.

### Tools

- Before writing code to build, check or clean something up, look for an existing command-line
  tool, or a few in a row, that tox can run instead: "The more code we write, the more code we
  have to test."
- Pin the version of every tool and library the build uses, like a code generator and its
  template engine, so a new release can't quietly change what the build makes.

### Data files (JSON)

- Two-space indents in JSON and YAML, and four in code. This is Joseph's preference: "Four spaces
  in code, 2 in JSON or YAML."
- A coordinate goes on one line, like `"at": [4.5, 6]`, because it is one value: splitting its x, y
  and z apart is like splitting a number's whole and decimal parts. So does each row of a table
  copied from a book, like a row of a printed rate table, `"zone_3": [4.5, 6.25, 8, 9.75]`, so
  the rows read like the book's. A layout check tells a table by its shape: an object of two or
  more rows, each an array of only numbers, all the same length. A short array isn't kept on one
  line just for being short.
- Don't bake in what should be passed in when the code runs (for example, a report doesn't fix its
  date range or its recipients), so one file serves every run, and a run can be changed without
  editing code.
- A field that belongs to every object of a kind is required in that kind's schema, rather than
  being optional, and its default, even a sentinel meaning "not set", goes in the base data files.
  All defaults live in one place.

### Tests

- Test each function on its own, so a failing test points at one function, and parametrize tests
  that differ only in their inputs and expected results, so one test body covers many cases.
- A function tested only through the function that calls it counts as untested. When a function
  works in steps, each step gets its own unit tests, beside the tests of the whole: "Your tests
  are too high level... We need more unit tests." More unit tests than component tests, and more
  component tests than end-to-end ones, because a failing unit test says where the bug is and an
  end-to-end failure only says that there is one.
- Don't write automated tests of individual settings files. Test how settings files are built in
  general, and check a file when it's loaded for use, raising a clear error then. "Data files
  aren't code, so we need to be very careful what parts of them we make tests for, if any. It's
  much better practice to test our code separately from the datafiles." Tests of each file were
  also what pushed an earlier project past 1,000 tests, and a file is checked when it loads
  anyway.
- Name each test, and each helper class in the tests, for the behavior it checks, like
  `RetriesOnTimeout` rather than `Handler`. A vague name gets misread: Joseph has read a test's name
  as checking something quite different from what the test did. The names also get printed
  out and "used for assertions, which need to read something like documentation."
- "Avoid test-specific functions in production code, if possible." Helpers for tests live in the
  test code, for example a test recorder built on the production one.
- "Test your code, not someone else's code." Test our code and how it uses library code, not
  that the library works, like a dataclass refusing a new attribute: "That's something handled by
  dataclass, library code." The same goes for third-party utilities, and for another of our own
  modules when testing a module that uses it.
- Shared code, and its tests, never names what one of its users adds, like one customer's settings
  in a shared library, so the shared code works without any of them: users import the shared code,
  never the reverse. A user's own rules are tested in its own tests, and a check that both need
  goes in a test helper that both use.
- A test checks only what the code promises, not what it happens to do today. Where an order
  isn't part of the interface, compare the results without their order (as sets, for example), so
  a change under the hood doesn't break the test: "While it's neat that they hear them in the
  order they went in, that isn't something guaranteed by our interface. It isn't something we
  should ever rely on." The same goes for code that uses another part of the code: it relies only
  on what that part promises. "Test and build to the interface."
- Keep the test suite small enough to follow: it "shouldn't be so complex that it needs 1000
  tests."
- Tests must pass, with line coverage of at least 90%, before a pull request can merge, because
  passing tests alone don't show "that there's enough of them".

### Pull requests and issues

- Open a draft pull request as soon as work starts on a branch, so Joseph can follow the changes:
  "I want the draft PR as soon as work starts so I can start reviewing quickly."
- One concern per pull request ("New PR for the readability cleanup", "Yes make the package PR"),
  and separate commits for separate changes in one pull request: "I'd like to have feature
  specific PRs that don't have merge conflicts so the reviews are small and so merge conflicts are
  easier to resolve."
- Ask design questions as replies on the pull request, so other people and agents working on it
  can follow the conversation. Ask each one as a review comment on the line of the diff it's
  about, so Joseph can reply in a thread and resolve it; a top-level comment is only for a question
  that touches no code.
- When a review comment needs a code change: reply first with what will change, then push, then
  reply again, so Joseph knows at once that the comment was understood, and what's coming, before
  the push lands.
- Future work goes into a question on the pull request, not a TODO comment or an issue: "Put it
  into questions on the PR. When we get ready to finish a task, I'll have you look through it to
  see if you can find good issues/tasks."
- In a public repo, commits carry a placeholder email, never Joseph's real address, so his address
  isn't published with the code.

## Python

- The code conforms to PEP 8, so the code reads like other Python, and because PEP 8 leads to
  well-thought-out code.
- flake8 and pylint, both at 100 characters, run by tox (`tox -e lint`), because each catches
  problems the other misses.
- A method's first parameter is `self`: "self. Always self."
- Handling an exception (see "Any language") is `try`/`except` in Python.
- A one-line `if x: y` that stays carries `# noqa: E701  # pylint: disable=multiple-statements`,
  so the check stays on everywhere else (see "Never turn a check off globally" above).
- Import the modules you use directly, not a parent module imported only for what it does to the
  path, so each file shows what it really depends on, and what it uses is easy to look up in the
  code or in the documentation.
- Import the module by its full path and name things through it: `import a.b`, then `a.b.c` in the
  code, never `from a import b`, for modules too. A name pulled in with `from` reads as an undefined
  variable until you scroll to the top: "It's like C-style includes, which is the devil." The
  exception is a third-party library whose docs show another style.
- Don't use `from __future__ import annotations`. From Python 3.14, type hints are read only when
  something asks for them, so a hint can name a class imported only for type checking (under
  `TYPE_CHECKING`) without quotes: "Since we're using the newer version of Python, can we get rid
  of "__future__"".
- When one side of an import cycle needs the other only for type hints, import it under
  `if typing.TYPE_CHECKING:`, so the import exists only for mypy, rather than importing it plainly
  and turning off pylint's cyclic-import check: "I'd rather have an if statement than a lint
  disable on something that could end up being a confusing nasty import bug."
- Organize code as packages, with imports handled through the packages' `__init__.py`, rather than
  adding folders to `sys.path`: "Import bugs and Python packaging has historically caused me a LOT
  of grief, and I'm less willing to overrule the linter in this area of things."
- Use dataclasses and type hints, and check that the typing is correct as part of the tests: mypy
  in strict mode, run by tox in the tests check on GitHub, so every function has hints and
  a wrong type fails the check like a failing test. Joseph has worked on large codebases where the
  types were unclear, attributes were added on the fly, setup was ad hoc and objects were writable
  when they didn't need to be, and "the result was difficult to trace bugs." With an LLM doing the
  development, "I want as many guardrails up as possible."
- Unless there's a good reason not to, a class is a dataclass: "It makes it easier to see what
  attributes to expect and give you a good place to make it so there's no attributes added,
  later." A dataclass is frozen or slotted, "so we don't accidentally add attributes to it."
- Make a dataclass frozen wherever it can be: "Constant is always preferable," and "The fewer
  mutable objects I pass around, the less likely I am to screw things up." When an object's
  contents are gathered a piece at a time, gather them in lists first and build the frozen object
  once they're all in, with tuples, frozensets and frozendicts in place of lists, sets and dicts.
- Slot a dataclass, rather than freezing it, only where it has to change. An object that other
  code answers by filling it in, like an event whose listeners set its result, is such a case:
  slot it, rather than give a frozen object lists that exist only so it has somewhere to carry the
  answers: "It's silly adding unnecessary lists to [pub/sub] events so that we have a place for
  an immutable object to carry data."
- A class that implements a Protocol names it as a base class, so the code says so and mypy checks
  the class where it's defined: "Explicit is better than implicit."
- Mark tests with explicit labels, written out on each test file, like
  `pytestmark = [pytest.mark.checkout, pytest.mark.payment]`.
