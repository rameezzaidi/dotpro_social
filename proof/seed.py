"""Ready-made skill tests (data migration + seed command dono yahi use karte hain)."""

DATA = [
    ("python", "Python Fundamentals", "Python", "Core syntax, data structures and common idioms.", [
        ("Which of these is an immutable type in Python?", "list", "dict", "tuple", "set", "c", "Tuples cannot be changed after creation."),
        ("What does `len({'a': 1, 'b': 2})` return?", "1", "2", "3", "Error", "b", "len of a dict counts its keys."),
        ("What is the output of `[x*x for x in range(3)]`?", "[0, 1, 4]", "[1, 4, 9]", "[0, 1, 2]", "[0, 2, 4]", "a", "range(3) gives 0, 1, 2."),
        ("Which keyword handles exceptions?", "catch", "except", "rescue", "handle", "b", "Python uses try/except."),
        ("What does `'abc'.upper()` return?", "'abc'", "'Abc'", "'ABC'", "None", "c", "upper() returns an uppercase copy."),
        ("How do you open a file safely so it closes automatically?", "open() only", "with open(...) as f", "file.begin()", "try open", "b", "The with statement is a context manager."),
    ]),
    ("sql", "SQL Essentials", "SQL", "Queries, joins, grouping and filtering.", [
        ("Which clause filters rows before grouping?", "HAVING", "WHERE", "ORDER BY", "LIMIT", "b", "WHERE filters rows; HAVING filters groups."),
        ("Which JOIN returns only matching rows from both tables?", "LEFT JOIN", "RIGHT JOIN", "INNER JOIN", "FULL JOIN", "c", "INNER JOIN keeps matches only."),
        ("What does `COUNT(*)` return?", "Number of columns", "Number of rows", "Sum of values", "Distinct values", "b", "COUNT(*) counts rows."),
        ("Which statement removes all rows but keeps the table?", "DROP TABLE", "DELETE FROM t", "REMOVE t", "CLEAR t", "b", "DELETE FROM (or TRUNCATE) empties the table."),
        ("Which keyword sorts results descending?", "DESC", "DOWN", "REVERSE", "LOW", "a", "ORDER BY col DESC."),
        ("A primary key must be...", "Nullable and repeating", "Unique and not null", "Always text", "A foreign key", "b", "Primary keys uniquely identify rows."),
    ]),
    ("digital-marketing", "Digital Marketing Basics", "Digital Marketing", "SEO, ads, analytics and funnels.", [
        ("What does CTR stand for?", "Cost To Reach", "Click-Through Rate", "Customer Total Revenue", "Content Traffic Ratio", "b", "CTR = clicks / impressions."),
        ("SEO mainly aims to improve...", "Paid ad spend", "Organic search visibility", "Email deliverability", "Server speed only", "b", "SEO targets unpaid search results."),
        ("CPC means...", "Cost Per Click", "Content Per Customer", "Click Per Campaign", "Conversion Per Channel", "a", "You pay per click in PPC."),
        ("Which metric measures visitors leaving after one page?", "Bounce rate", "CTR", "ROAS", "CPM", "a", "Bounce rate = single-page sessions."),
        ("A/B testing is used to...", "Compare two variants", "Hide ads", "Increase server load", "Replace analytics", "a", "It compares variant performance."),
        ("ROAS is...", "Revenue per ad spend", "Reach over audience size", "Rate of ad sessions", "Return on all spend", "a", "ROAS = revenue / ad spend."),
    ]),
    ("project-management", "Project Management", "Project Management", "Planning, agile and risk basics.", [
        ("In Scrum, a short time-boxed iteration is called a...", "Sprint", "Phase", "Milestone", "Epic", "a", "Sprints are typically 1-4 weeks."),
        ("What does the 'critical path' show?", "Cheapest tasks", "Longest dependent task chain", "Team availability", "Risks only", "b", "It determines minimum project duration."),
        ("Scope creep means...", "Uncontrolled growth of scope", "Early delivery", "Budget saving", "Team growth", "a", "Unmanaged changes expand the scope."),
        ("A risk register is used to...", "Track and plan for risks", "Log timesheets", "Store invoices", "Hire staff", "a", "It records risks, owners and responses."),
        ("Who prioritises the backlog in Scrum?", "Scrum Master", "Product Owner", "Developers", "Stakeholders only", "b", "The Product Owner orders the backlog."),
        ("A Gantt chart mainly visualises...", "Schedules over time", "Budget variance", "Team morale", "Code quality", "a", "Tasks plotted against a timeline."),
    ]),
    ("php", "PHP Practical", "PHP", "Arrays, strings, OOP and common PHP behaviour (code-based).", [
        ("What does this print?\n$a = [1, 2, 3];\necho count($a) . array_sum($a);", "6", "36", "3 6", "Error", "b", "count is 3 and array_sum is 6, concatenated: 36."),
        ("Which operator checks value AND type equality?", "==", "===", "=", "<=>", "b", "=== compares type and value."),
        ("What does this output?\nvar_dump(0 == 'abc');  // PHP 8", "true", "false", "null", "Error", "b", "PHP 8 no longer treats a non-numeric string as 0 in comparisons."),
        ("Which function safely escapes output for HTML?", "addslashes()", "htmlspecialchars()", "strip_tags() only", "urlencode()", "b", "htmlspecialchars prevents XSS in HTML context."),
        ("How should SQL with user input be written in PDO?", "String concatenation", "Prepared statements with bound params", "addslashes then query", "eval()", "b", "Prepared statements prevent SQL injection."),
        ("What does `??` do in `$x = $a ?? 'default';`?", "Logical OR", "Null coalescing: uses default if $a is null or unset", "Ternary", "Spread", "b", "?? returns the left side unless it is null/undefined."),
        ("Which keyword makes a class method callable without an instance?", "final", "abstract", "static", "private", "c", "static methods belong to the class."),
        ("What is Composer?", "A PHP framework", "A dependency manager for PHP", "A template engine", "A web server", "b", "Composer installs and autoloads packages."),
    ]),
    ("laravel", "Laravel Practical", "Laravel", "Routing, Eloquent, validation and Artisan.", [
        ("Which command creates a model AND its migration?", "php artisan make:model Post -m", "php artisan new:model Post", "php artisan migrate:model Post", "php artisan make:table Post", "a", "-m adds a migration."),
        ("What does `Post::where('active', 1)->first()` return?", "Collection of all rows", "The first matching model or null", "Boolean", "Query string", "b", "first() returns one model or null."),
        ("Where do you declare web routes in a standard Laravel app?", "routes/web.php", "app/routes.php", "config/routes.php", "public/index.php", "a", "routes/web.php holds web routes."),
        ("Which Eloquent feature avoids the N+1 query problem?", "chunk()", "Eager loading with with()", "tap()", "toSql()", "b", "with('relation') loads relations in one extra query."),
        ("How do you protect forms against CSRF in Blade?", "@csrf", "@secure", "@token_off", "{{ csrf }}", "a", "@csrf adds the hidden token field."),
        ("Which is a valid validation rule string?", "'required|email|max:255'", "'must,email'", "'email=true'", "'need:email'", "a", "Rules are separated by |."),
        ("What is middleware used for?", "Filtering HTTP requests before they reach the controller", "Writing SQL", "Compiling CSS", "Sending queued mail only", "a", "Middleware wraps the request pipeline (auth, throttle, ...)."),
        ("What does `php artisan migrate:rollback` do?", "Deletes the database", "Reverts the last batch of migrations", "Seeds data", "Clears cache", "b", "It undoes the latest migration batch."),
    ]),
    ("react", "React Practical", "React", "Components, hooks and state (code-based).", [
        ("What is logged on the first render?\nconst [n, setN] = useState(5);\nconsole.log(n);", "0", "undefined", "5", "null", "c", "useState returns the initial value on first render."),
        ("Which hook runs side effects after render?", "useMemo", "useEffect", "useRef", "useId", "b", "useEffect is for side effects."),
        ("What does an empty dependency array do?\nuseEffect(() => {...}, []);", "Runs on every render", "Runs once after the first render", "Never runs", "Runs before render", "b", "[] means no dependencies: run once on mount."),
        ("Why does a list need a stable `key` prop?", "For CSS styling", "So React can match items between renders", "To sort the list", "To make it accessible only", "b", "Keys let React identify items when the list changes."),
        ("How do you update state based on previous state?", "setN(n + 1) always", "setN(prev => prev + 1)", "n++", "this.state.n++", "b", "The functional form avoids stale values."),
        ("Which is TRUE about props?", "A child may mutate them", "They are read-only inputs from the parent", "They are global state", "They are only strings", "b", "Props are immutable for the receiving component."),
        ("What does `useRef` return?", "A mutable object that persists across renders", "A state setter", "A promise", "A DOM clone", "a", "ref.current persists without causing re-renders."),
        ("Which renders nothing?\nreturn cond && <p>Hi</p>;  // cond = false", "Renders 'false' text", "Renders nothing", "Throws", "Renders <p>", "b", "false is not rendered."),
    ]),
    ("excel", "Excel Practical", "Excel", "Formulas, lookups and pivot tables.", [
        ("Which function looks up a value in the first column and returns from another column?", "VLOOKUP", "COUNTIF", "CONCAT", "ROUND", "a", "VLOOKUP(value, range, col, FALSE)."),
        ("What does =SUMIF(A:A,\"Paid\",B:B) do?", "Counts Paid", "Sums B where A is Paid", "Sums A", "Averages B", "b", "SUMIF sums the sum_range where the criteria match."),
        ("What does $A$1 mean?", "Relative reference", "Absolute reference that does not move when copied", "Named range", "Error", "b", "$ locks the row and column."),
        ("Which newer function replaces VLOOKUP and can look left?", "XLOOKUP", "HLOOKUP", "MATCHALL", "FINDX", "a", "XLOOKUP searches any column and returns any column."),
        ("What is a pivot table used for?", "Spell checking", "Summarising and grouping data quickly", "Printing", "Locking cells", "b", "Pivots aggregate data by categories."),
        ("What does =IFERROR(A1/B1,0) return when B1 is 0?", "#DIV/0!", "0", "A1", "Blank", "b", "IFERROR returns the fallback on any error."),
        ("Which shortcut-free formula joins first name in A1 and last name in B1 with a space?", "=A1+B1", "=A1&\" \"&B1", "=JOIN(A1,B1)", "=A1 B1", "b", "& concatenates text."),
        ("What does =COUNTA(A1:A10) count?", "Only numbers", "Non-empty cells", "Only text", "Errors", "b", "COUNTA counts cells that are not empty."),
    ]),
    ("javascript", "JavaScript Practical", "JavaScript", "Closures, async, arrays and equality (code-based).", [
        ("What is the output?\nconsole.log([1,2,3].map(x => x * 2));", "[1,2,3]", "[2,4,6]", "6", "undefined", "b", "map returns a new array with each value doubled."),
        ("What does `typeof null` return?", "'null'", "'object'", "'undefined'", "'number'", "b", "A historical quirk: typeof null is 'object'."),
        ("What is logged?\nconsole.log(1 + '2');", "3", "'12'", "NaN", "Error", "b", "+ with a string concatenates: '12'."),
        ("Which keyword declares a block-scoped variable that can be reassigned?", "var", "let", "const", "def", "b", "let is block scoped and reassignable."),
        ("What does `await` do?", "Blocks the whole page", "Pauses the async function until the promise settles", "Creates a thread", "Cancels a promise", "b", "await suspends only the async function."),
        ("What is `===`?", "Loose equality", "Strict equality (no type coercion)", "Assignment", "Identity of functions only", "b", "=== compares type and value."),
        ("What does this print?\nfor (var i=0;i<3;i++) setTimeout(()=>console.log(i),0);", "0 1 2", "3 3 3", "undefined x3", "Error", "b", "var is function scoped: all callbacks see i = 3."),
        ("Which method removes the last element of an array and returns it?", "shift()", "pop()", "splice(0)", "slice(-1)", "b", "pop removes and returns the last item."),
    ]),
]


def seed(Assessment, Question):
    for slug, title, skill, desc, qs in DATA:
        a, created = Assessment.objects.get_or_create(slug=slug, defaults={"title": title, "skill_name": skill, "description": desc})
        if created or not a.questions.exists():
            for t, o1, o2, o3, o4, correct, why in qs:
                Question.objects.create(assessment=a, text=t, a=o1, b=o2, c=o3, d=o4, correct=correct, explanation=why)
