"""Blackjack round logic for the Dash interface."""

import random
from typing import Dict, List, Optional

RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
SUITS = ("♠", "♥", "♦", "♣")
Card = Dict[str, str]
INITIAL_BALANCE_CENTS = 0
WAGER_STEP_CENTS = 1_000
CHIP_DENOMINATIONS_CENTS = (
    500,
    1_000,
    2_500,
    5_000,
    10_000,
    50_000,
    100_000,
)
MIN_CHIP_DENOMINATION_CENTS = 500
FUNDING_AMOUNTS = (
    {"amount_cents": 1_000, "label": "$10", "level": "Beginner"},
    {"amount_cents": 2_500, "label": "$25", "level": "Junior Developer"},
    {"amount_cents": 5_000, "label": "$50", "level": "Experienced developer"},
    {"amount_cents": 10_000, "label": "$100", "level": "Senior developer"},
    {"amount_cents": 100_000, "label": "$1,000", "level": "Code Master Wizard"},
)


def is_valid_wager_cents(amount_cents: int) -> bool:
    return amount_cents > 0 and amount_cents % WAGER_STEP_CENTS == 0


def max_valid_wager_cents(balance_cents: int) -> int:
    return max(0, balance_cents) // WAGER_STEP_CENTS * WAGER_STEP_CENTS


def can_add_bet_chip_cents(
    current_bet_cents: int, balance_cents: int, amount_cents: int
) -> bool:
    if amount_cents not in CHIP_DENOMINATIONS_CENTS:
        return False
    new_bet_cents = current_bet_cents + amount_cents
    remaining_cents = balance_cents - new_bet_cents
    return new_bet_cents <= balance_cents and (
        is_valid_wager_cents(new_bet_cents)
        or remaining_cents >= MIN_CHIP_DENOMINATION_CENTS
    )


FUNDING_QUESTIONS = (
    {
        "topic": "Java",
        "amount_cents": 1_000,
        "prompt": "Which keyword creates a new object in Java?",
        "options": [
            {"label": "A. class", "value": "A"},
            {"label": "B. new", "value": "B"},
            {"label": "C. make", "value": "C"},
            {"label": "D. create", "value": "D"},
        ],
        "answer": "B",
        "hint": "Look for the keyword commonly followed by a constructor call.",
    },
    {
        "topic": "Python",
        "amount_cents": 1_000,
        "prompt": "What does len(['cat', 'dog']) return?",
        "options": [
            {"label": "A. 1", "value": "A"},
            {"label": "B. 2", "value": "B"},
            {"label": "C. 5", "value": "C"},
            {"label": "D. 10", "value": "D"},
        ],
        "answer": "B",
        "hint": "len counts how many items are in the list, not the letters in each item.",
    },
    {
        "topic": "SQL",
        "amount_cents": 1_000,
        "prompt": "Which SQL command reads data from a table?",
        "options": [
            {"label": "A. SELECT", "value": "A"},
            {"label": "B. INSERT", "value": "B"},
            {"label": "C. DELETE", "value": "C"},
            {"label": "D. UPDATE", "value": "D"},
        ],
        "answer": "A",
        "hint": "This command is also used to choose which columns to return.",
    },
    {
        "topic": "Python",
        "amount_cents": 2_500,
        "prompt": "Which keyword defines a function in Python?",
        "options": [
            {"label": "A. func", "value": "A"},
            {"label": "B. function", "value": "B"},
            {"label": "C. def", "value": "C"},
            {"label": "D. lambda", "value": "D"},
        ],
        "answer": "C",
        "hint": "It is a short, three-letter keyword.",
    },
    {
        "topic": "Java",
        "amount_cents": 2_500,
        "prompt": "Which primitive type stores true or false?",
        "options": [
            {"label": "A. int", "value": "A"},
            {"label": "B. char", "value": "B"},
            {"label": "C. boolean", "value": "C"},
            {"label": "D. double", "value": "D"},
        ],
        "answer": "C",
        "hint": "The type's name is derived from the word 'Boolean'.",
    },
    {
        "topic": "SQL",
        "amount_cents": 2_500,
        "prompt": "Which clause filters rows before a query groups them?",
        "options": [
            {"label": "A. HAVING", "value": "A"},
            {"label": "B. WHERE", "value": "B"},
            {"label": "C. ORDER BY", "value": "C"},
            {"label": "D. GROUP BY", "value": "D"},
        ],
        "answer": "B",
        "hint": "This clause is evaluated before GROUP BY.",
    },
    {
        "topic": "Java",
        "amount_cents": 5_000,
        "prompt": "Which collection is designed to store unique elements?",
        "options": [
            {"label": "A. ArrayList", "value": "A"},
            {"label": "B. HashSet", "value": "B"},
            {"label": "C. LinkedList", "value": "C"},
            {"label": "D. Vector", "value": "D"},
        ],
        "answer": "B",
        "hint": "Think of the collection that models a mathematical set.",
    },
    {
        "topic": "SQL",
        "amount_cents": 5_000,
        "prompt": "Which clause groups rows that share a value?",
        "options": [
            {"label": "A. GROUP BY", "value": "A"},
            {"label": "B. ORDER BY", "value": "B"},
            {"label": "C. WHERE", "value": "C"},
            {"label": "D. DISTINCT", "value": "D"},
        ],
        "answer": "A",
        "hint": "This is commonly paired with aggregate functions like COUNT.",
    },
    {
        "topic": "Python",
        "amount_cents": 5_000,
        "prompt": "What does dict.get('x', 0) return when 'x' is absent?",
        "options": [
            {"label": "A. It raises KeyError", "value": "A"},
            {"label": "B. None, always", "value": "B"},
            {"label": "C. The supplied default, 0", "value": "C"},
            {"label": "D. An empty dictionary", "value": "D"},
        ],
        "answer": "C",
        "hint": "Compare direct indexing with a lookup method that accepts a fallback.",
    },
    {
        "topic": "Java",
        "amount_cents": 10_000,
        "prompt": "What must an overriding method do with respect to the method it replaces?",
        "options": [
            {"label": "A. Keep a compatible signature and return type", "value": "A"},
            {"label": "B. Be declared static", "value": "B"},
            {"label": "C. Use a different method name", "value": "C"},
            {"label": "D. Be declared private", "value": "D"},
        ],
        "answer": "A",
        "hint": "The compiler checks whether callers can continue using it as the original method.",
    },
    {
        "topic": "Python",
        "amount_cents": 10_000,
        "prompt": "Why can a mutable default argument cause surprising behavior across function calls?",
        "options": [
            {"label": "A. It is recreated on every call", "value": "A"},
            {"label": "B. The same object is reused between calls", "value": "B"},
            {"label": "C. Python converts it to a tuple", "value": "C"},
            {"label": "D. It is shared only by recursive calls", "value": "D"},
        ],
        "answer": "B",
        "hint": "Default expressions are evaluated when the function is defined.",
    },
    {
        "topic": "SQL",
        "amount_cents": 10_000,
        "prompt": "Which join returns all rows from the left table, with matching rows from the right when available?",
        "options": [
            {"label": "A. INNER JOIN", "value": "A"},
            {"label": "B. CROSS JOIN", "value": "B"},
            {"label": "C. LEFT JOIN", "value": "C"},
            {"label": "D. RIGHT JOIN", "value": "D"},
        ],
        "answer": "C",
        "hint": "The join type's name describes which side is preserved.",
    },
    {
        "topic": "Java",
        "amount_cents": 100_000,
        "prompt": "Which approach is generally safest for publishing a shared mutable map across threads?",
        "options": [
            {"label": "A. Use HashMap and synchronize only reads", "value": "A"},
            {"label": "B. Use a concurrent map and define update semantics", "value": "B"},
            {"label": "C. Use TreeMap because it sorts keys", "value": "C"},
            {"label": "D. Use any map if the reference is final", "value": "D"},
        ],
        "answer": "B",
        "hint": "Thread safety of the reference does not make compound updates atomic.",
    },
    {
        "topic": "Python",
        "amount_cents": 100_000,
        "prompt": "For CPU-bound Python work, which statement about threads in standard CPython is generally accurate?",
        "options": [
            {"label": "A. Threads always execute Python bytecode in parallel", "value": "A"},
            {"label": "B. The GIL can limit parallel bytecode execution; processes may help", "value": "B"},
            {"label": "C. Threads are never useful", "value": "C"},
            {"label": "D. The GIL makes all shared data race-free", "value": "D"},
        ],
        "answer": "B",
        "hint": "Consider the interpreter lock and the difference between I/O-bound and CPU-bound tasks.",
    },
    {
        "topic": "SQL",
        "amount_cents": 100_000,
        "prompt": "A query became slow after a table grew. What is the best first step before adding an index?",
        "options": [
            {"label": "A. Add an index to every filtered column", "value": "A"},
            {"label": "B. Inspect the execution plan and measure the bottleneck", "value": "B"},
            {"label": "C. Replace every join with a subquery", "value": "C"},
            {"label": "D. Increase the query timeout", "value": "D"},
        ],
        "answer": "B",
        "hint": "Observe what the database is doing before changing the query based on a guess.",
    },
)


def _make_funding_question(
    amount_cents: int,
    topic: str,
    prompt: str,
    choices: tuple,
    answer: str,
    hint: str,
) -> dict:
    return {
        "topic": topic,
        "amount_cents": amount_cents,
        "prompt": prompt,
        "options": [
            {"label": "{}. {}".format(chr(65 + index), choice), "value": chr(65 + index)}
            for index, choice in enumerate(choices)
        ],
        "answer": answer,
        "hint": hint,
    }


ADDITIONAL_FUNDING_QUESTIONS = (
    (1_000, "Java", "Which marker starts a single-line comment?", ("//", "/*", "#", "<!--"), "A", "Think of the symbol pair used for division."),
    (1_000, "Java", "Which is a valid Java String declaration?", ('String name = "Ada";', "string name = Ada;", "text name = 'Ada';", "char name = \"Ada\";"), "A", "Java type names are case-sensitive, and text values need quotes."),
    (1_000, "Java", "Which value represents true in Java?", ("TRUE", "True", "true", "1"), "C", "Java uses lowercase keywords for boolean values."),
    (1_000, "Java", "Which statement prints text to the console?", ("System.out.println(\"Hi\");", "console.print(\"Hi\");", "print.console(\"Hi\");", "echo(\"Hi\");"), "A", "The standard output stream is accessed through System.out."),
    (1_000, "Java", "Which operator assigns a value to a variable?", ("==", "=", "!=", "<="), "B", "One of these checks equality; the simpler one stores a value."),
    (1_000, "Python", "Which pair of brackets creates a list?", ("{}", "[]", "()", "<>"), "B", "The same brackets are used to access an item by index."),
    (1_000, "Python", "Which built-in function displays text?", ("show()", "write()", "print()", "output()"), "C", "It has the same name as a common classroom action."),
    (1_000, "Python", "Complete `positive = ...` to keep only positive values from `numbers`.", ("[number for number in numbers if number > 0]", "[number for number in numbers if number < 0]", "[number > 0 for number in numbers]", "numbers.filter(number > 0)"), "A", "In a list comprehension, put each retained value before `for` and the filter after `if`."),
    (1_000, "Python", "Which value represents true in Python?", ("TRUE", "True", "true", "1"), "B", "Python capitalizes the first letter of this boolean value."),
    (1_000, "Python", "Which character begins a Python comment?", ("//", "#", "/*", "--"), "B", "It is also commonly used in hashtags."),
    (1_000, "SQL", "Which symbol selects every column in a table?", ("*", "%", "ALL()", "COLUMNS"), "A", "This symbol is often called a wildcard."),
    (1_000, "SQL", "Which command adds a new row to a table?", ("SELECT", "INSERT", "UPDATE", "CREATE"), "B", "The command name describes putting data into a table."),
    (1_000, "SQL", "Which clause sorts query results?", ("SORT", "GROUP BY", "ORDER BY", "ARRANGE"), "C", "It is commonly followed by ASC or DESC."),
    (1_000, "SQL", "Which aggregate counts rows?", ("SUM(*)", "COUNT(*)", "ROWS(*)", "TOTAL(*)"), "B", "Its name directly describes what it does."),
    (1_000, "SQL", "Which clause selects rows matching a condition?", ("WHERE", "ORDER BY", "SELECT", "INTO"), "A", "It appears after FROM and before GROUP BY."),

    (2_500, "Java", "What is the index of the first element in a Java array?", ("0", "1", "-1", "It depends on the array"), "A", "Java arrays use zero-based indexing."),
    (2_500, "Java", "How should two String values usually be compared for equal contents?", ("Use == only", "Use equals()", "Use compareTo() == 1", "Use same()"), "B", "One operator checks whether references are identical, not their text."),
    (2_500, "Java", "What is the usual name for a class method that initializes a new instance?", ("Initializer", "Constructor", "Builder", "Factory"), "B", "It has the same name as its class."),
    (2_500, "Java", "Which keyword declares a class that cannot be subclassed?", ("static", "final", "const", "sealed"), "B", "This keyword also prevents reassignment of a variable."),
    (2_500, "Java", "Which keyword is used to create a subclass?", ("implements", "extends", "inherits", "super"), "B", "It appears in a class declaration before the parent class name."),
    (2_500, "Python", "What values does list(range(3)) contain?", ("[1, 2, 3]", "[0, 1, 2]", "[0, 1, 2, 3]", "[3]"), "B", "The stop value is excluded, and the default start is zero."),
    (2_500, "Python", "Which list method adds one item to the end?", ("push()", "append()", "extend_one()", "insert_end()"), "B", "It adds its argument after the current last item."),
    (2_500, "Python", "Which construct handles an exception?", ("try/except", "if/error", "catch/throw", "check/fail"), "A", "The handler keyword follows the block that may fail."),
    (2_500, "Python", "How do you check that value is None?", ("value == null", "value is None", "value === None", "isNone(value)"), "B", "Python has a dedicated identity-checking keyword and a capitalized singleton."),
    (2_500, "Python", "Which built-in collection stores key-value pairs?", ("list", "tuple", "dict", "set"), "C", "Look up a value by supplying its associated key."),
    (2_500, "SQL", "How do you test whether a column has no value?", ("column = NULL", "column IS NULL", "column == NULL", "column EMPTY"), "B", "SQL uses a special predicate rather than ordinary equality for NULL."),
    (2_500, "SQL", "Which command changes values in existing rows?", ("INSERT", "UPDATE", "CREATE", "SELECT"), "B", "It is typically followed by SET and optionally WHERE."),
    (2_500, "SQL", "Which join returns rows with matching keys from both tables?", ("INNER JOIN", "LEFT JOIN", "FULL JOIN", "CROSS JOIN"), "A", "It keeps only rows that match on both sides."),
    (2_500, "SQL", "What does DESC specify in ORDER BY?", ("Descending order", "Distinct rows", "Default values", "A database schema"), "A", "It reverses the usual ascending sort."),
    (2_500, "SQL", "Which clause groups rows for aggregate calculations?", ("ORDER BY", "GROUP BY", "WHERE", "LIMIT"), "B", "It collects rows with equal values before applying aggregates."),

    (5_000, "Java", "What is try-with-resources designed to do?", ("Retry failed code", "Close AutoCloseable resources automatically", "Catch every exception", "Create a thread"), "B", "Think about cleanup that should happen even when a block exits exceptionally."),
    (5_000, "Java", "What contract should classes follow when overriding equals()?", ("Equal objects must have equal hash codes", "Equal objects must have different hash codes", "hashCode() must return the object address", "equals() must compare every field"), "A", "Hash-based collections depend on consistency between these methods."),
    (5_000, "Java", "What does Optional.ofNullable(null) produce?", ("An exception", "Optional.empty()", "Optional.of(null)", "A null Optional reference"), "B", "This factory accepts null and represents its absence safely."),
    (5_000, "Java", "What does declaring a reference final guarantee?", ("The referenced object is immutable", "The variable cannot be reassigned", "The object is thread-safe", "The variable is compile-time constant"), "B", "It restricts assignment to the reference, not mutations to the object."),
    (5_000, "Java", "What can a default method in an interface provide?", ("An inherited implementation", "A constructor", "A mutable instance field", "A private class"), "A", "It allows an interface to add behavior without requiring every implementer to define it."),
    (5_000, "Python", "Why can a list used as a default argument be surprising?", ("It is converted to a tuple", "The same list object is reused across calls", "It is copied on every call", "It is shared only by subclasses"), "B", "Default expressions are evaluated once when the function is defined."),
    (5_000, "Python", "What does a shallow copy of a nested list preserve?", ("Independent copies of all inner objects", "References to the original inner objects", "Only immutable values", "No references to the original"), "B", "The outer container is copied, but nested members are not recursively copied."),
    (5_000, "Python", "What does a generator function use to yield values lazily?", ("return", "yield", "await", "defer"), "B", "Calling such a function produces an iterator that can resume."),
    (5_000, "Python", "What is the average lookup complexity of a dictionary by key?", ("O(1)", "O(log n)", "O(n log n)", "O(n²)"), "A", "Hashing provides direct access on average, though collisions can affect worst cases."),
    (5_000, "Python", "What does a with statement commonly manage?", ("A context manager's setup and cleanup", "A loop counter", "A global variable", "A type conversion"), "A", "It invokes methods that bracket the body with entry and exit behavior."),
    (5_000, "SQL", "Which clause filters groups after aggregate calculations?", ("WHERE", "HAVING", "ORDER BY", "FROM"), "B", "It is applied to grouped results, unlike row filtering."),
    (5_000, "SQL", "What is a common tradeoff of adding an index?", ("Faster reads but extra storage and write cost", "Faster writes with no storage cost", "It removes the need for constraints", "It guarantees every query is faster"), "A", "Indexes must also be maintained when table data changes."),
    (5_000, "SQL", "In a composite index on (a, b), which lookup is generally supported by the leftmost-prefix rule?", ("Filter by a", "Filter only by b", "Filter by an unrelated c", "No single-column filters"), "A", "The leading column is the start of the indexed key order."),
    (5_000, "SQL", "What does EXPLAIN commonly show?", ("A query execution plan", "The table's full contents", "The database password", "A transaction's result rows"), "A", "It helps inspect how the database intends to execute a statement."),
    (5_000, "SQL", "What does a transaction rollback do?", ("Commits partial changes", "Undoes uncommitted changes", "Creates an index", "Locks the database permanently"), "B", "It returns the transaction to its earlier state before commit."),

    (10_000, "Java", "Does volatile make an increment such as count++ atomic?", ("Yes, every compound operation is atomic", "No, it provides visibility but not compound atomicity", "Yes, only for integers", "No, it disables synchronization"), "B", "An increment consists of more than one read/write step."),
    (10_000, "Java", "What does ExecutorService.shutdown() do?", ("Immediately interrupts every task", "Rejects new tasks while allowing submitted tasks to finish", "Waits forever for new tasks", "Deletes worker threads before tasks finish"), "B", "It begins an orderly shutdown rather than forcibly terminating workers."),
    (10_000, "Java", "What is a key benefit of ConcurrentHashMap over HashMap for concurrent access?", ("It sorts keys automatically", "It supports concurrent operations with internal coordination", "It permits null keys safely", "It makes all multi-step workflows atomic"), "B", "It is designed for concurrent map operations, but compound workflows still need care."),
    (10_000, "Java", "How should exceptions from a CompletableFuture chain generally be observed?", ("Ignore them; they always propagate to the caller", "Handle them with methods such as exceptionally or handle", "Catch them in the thread that created the future", "Convert them to null automatically"), "B", "Asynchronous failures are represented in the completion stage."),
    (10_000, "Java", "What does safe publication help ensure?", ("Another thread sees an initialized object's state", "An object can never be garbage collected", "Every method call is atomic", "The object is immutable"), "A", "It concerns visibility when an object is shared between threads."),
    (10_000, "Python", "Why can CPU-bound Python bytecode fail to scale with threads in standard CPython?", ("The GIL can serialize bytecode execution", "Threads cannot share memory", "The interpreter forbids loops", "Threads always run on one CPU by design"), "A", "The interpreter lock affects parallel execution of Python bytecode."),
    (10_000, "Python", "What can block an asyncio event loop?", ("Awaiting a non-blocking coroutine", "Calling a long synchronous operation on the event-loop thread", "Scheduling another task", "Returning control to the loop"), "B", "The loop cannot run other tasks until the current synchronous call returns."),
    (10_000, "Python", "When is asyncio.to_thread() often useful?", ("Running blocking I/O without blocking the event loop", "Speeding up pure Python CPU work across cores", "Replacing every coroutine", "Making a function thread-safe"), "A", "It moves a blocking call away from the event-loop thread."),
    (10_000, "Python", "What is the purpose of a connection pool?", ("Reuse and bound database connections", "Store query results permanently", "Encrypt every SQL statement", "Guarantee transactions never fail"), "A", "Creating connections is costly, and unbounded connections can exhaust a service."),
    (10_000, "Python", "What does a type annotation normally do at runtime?", ("Enforces the type on every assignment", "Provides metadata for tools; it is not automatic enforcement", "Converts the value to that type", "Prevents the function from being called"), "B", "Static analyzers use the information, but Python does not generally enforce it."),
    (10_000, "SQL", "Why can an index on a low-selectivity column be less useful?", ("It may match a large fraction of rows", "It cannot be stored on disk", "It prevents table scans", "It forces rows to be unique"), "A", "If most rows qualify, using the index may cost more than scanning the table."),
    (10_000, "SQL", "What is keyset pagination's main advantage over a large OFFSET?", ("It can continue from an indexed last-seen key", "It returns rows in random order", "It avoids needing an ORDER BY", "It always returns a consistent snapshot"), "A", "The next page is located relative to the last row rather than skipping many rows."),
    (10_000, "SQL", "What is the N+1 query problem?", ("One query fetches all related data", "A loop issues one additional query per result row", "A query uses N+1 indexes", "A transaction has too many columns"), "B", "Look for repeated database calls made while iterating over a collection."),
    (10_000, "SQL", "What does READ COMMITTED typically prevent compared with READ UNCOMMITTED?", ("Dirty reads", "All phantom reads", "All lost updates", "Every serialization anomaly"), "A", "A transaction should not see another transaction's uncommitted changes."),
    (10_000, "SQL", "Why inspect actual rows and timing in EXPLAIN ANALYZE?", ("Compare runtime behavior with the estimated plan", "It automatically fixes the query", "It disables indexes", "It guarantees identical future timings"), "A", "Actual measurements can expose inaccurate cardinality estimates or expensive plan steps."),

    (100_000, "Java", "Under the Java Memory Model, what does a volatile write/read pair establish for the same variable?", ("A happens-before relationship", "Atomicity for every object mutation", "A deep copy of the object", "Mutual exclusion across all threads"), "A", "Think of the visibility ordering guaranteed between a write and a later read."),
    (100_000, "Java", "What is a common risk of unsafe publication of a mutable object?", ("Another thread may observe incomplete or stale state", "The object is always copied twice", "The garbage collector cannot find it", "Its class is unloaded immediately"), "A", "Consider visibility guarantees when one thread hands a reference to another."),
    (100_000, "Java", "What problem does false sharing describe?", ("Threads modify independent variables on the same cache line and contend", "Two classes have the same name", "A lock is never released", "A map contains duplicate keys"), "A", "Hardware caches track memory in blocks larger than a single field."),
    (100_000, "Java", "What is the ABA problem in compare-and-set algorithms?", ("A value changes A→B→A, making a change appear absent", "A thread acquires two locks in order", "A value cannot be compared twice", "An array is indexed from one"), "A", "A simple equality check can miss an intermediate change if the value returns."),
    (100_000, "Java", "When are virtual threads generally a strong fit?", ("Large numbers of mostly blocking I/O tasks", "CPU-bound work requiring more cores", "Replacing all synchronization", "Hard real-time scheduling"), "A", "They reduce the cost of blocking tasks, not the amount of CPU work."),
    (100_000, "Python", "What should an asyncio coroutine generally do when it receives CancelledError?", ("Allow cancellation to propagate after cleanup", "Silently swallow it in every case", "Restart itself indefinitely", "Convert it to StopIteration"), "A", "Cancellation is cooperative control flow; cleanup belongs in finally blocks."),
    (100_000, "Python", "Why can a blocking database call inside async code harm throughput?", ("It occupies the event-loop thread", "It makes SQL results mutable", "It disables connection pooling", "It prevents garbage collection permanently"), "A", "While that call waits, the loop cannot schedule other coroutines."),
    (100_000, "Python", "What is a key difference between threads and processes for Python CPU work?", ("Processes can execute in separate interpreters and bypass the GIL limit", "Threads always use more memory than processes", "Processes share all Python objects without serialization", "Threads cannot perform I/O"), "A", "Separate processes do not share one interpreter lock, but communication has a cost."),
    (100_000, "Python", "Why might a database connection pool need a maximum size?", ("To avoid exhausting database and application resources", "To ensure every request gets a new connection", "To prevent SQL parameterization", "To guarantee zero latency"), "A", "Pools are a resource limit as well as a reuse mechanism."),
    (100_000, "Python", "What is a descriptor's __get__ method used for?", ("Customize attribute access", "Override the import system", "Intercept every function call globally", "Manage process creation"), "A", "Properties and bound methods rely on this part of Python's data model."),
    (100_000, "SQL", "Why can an index-only scan still need heap visibility checks in an MVCC database?", ("The index may not contain enough visibility information for every row", "Indexes never contain column values", "MVCC disables indexes", "Heap pages store query plans"), "A", "Visibility maps can let the engine skip checks only for pages known to be all-visible."),
    (100_000, "SQL", "What is a common cause of table bloat in an MVCC database such as PostgreSQL?", ("Dead row versions awaiting cleanup", "Too many SELECT columns", "A primary key with integers", "Using prepared statements"), "A", "Updates and deletes can leave obsolete tuple versions until maintenance reclaims space."),
    (100_000, "SQL", "What can stale statistics cause a query optimizer to do?", ("Choose a poor plan due to inaccurate cardinality estimates", "Corrupt committed rows", "Disable transaction isolation", "Skip SQL parsing"), "A", "Plan choice depends on estimates of how many rows operations will produce."),
    (100_000, "SQL", "Why can deep OFFSET pagination become expensive?", ("The engine may still walk and discard earlier rows", "OFFSET always disables ORDER BY", "It locks every row", "It requires a full table rewrite"), "A", "The database often has to advance past the skipped entries before returning a page."),
    (100_000, "SQL", "What is a reliable first step when investigating a production query regression?", ("Compare execution plans and measured row counts before changing indexes", "Add indexes to every referenced column", "Increase all connection limits", "Rewrite joins without measurements"), "A", "Evidence about plan changes and estimates helps isolate the regression."),
)

FUNDING_QUESTIONS += tuple(
    _make_funding_question(*question)
    for question in ADDITIONAL_FUNDING_QUESTIONS
)


def _question_source(question: dict) -> dict:
    prompt = question["prompt"].lower()
    topic = question["topic"]
    if topic == "Java":
        if "optional" in prompt:
            return {
                "label": "Java Optional API",
                "url": "https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/Optional.html",
            }
        if "completablefuture" in prompt:
            return {
                "label": "Java CompletableFuture API",
                "url": "https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/CompletableFuture.html",
            }
        if "concurrenthashmap" in prompt or "concurrent map" in prompt:
            return {
                "label": "Java ConcurrentHashMap API",
                "url": "https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ConcurrentHashMap.html",
            }
        if any(term in prompt for term in ("volatile", "happens-before", "memory model")):
            return {
                "label": "Java Language Specification: Threads and Locks",
                "url": "https://docs.oracle.com/javase/specs/jls/se21/html/jls-17.html",
            }
        if any(term in prompt for term in ("thread", "executor", "false sharing", "aba", "publication", "virtual")):
            return {
                "label": "Java Concurrency Tutorial",
                "url": "https://docs.oracle.com/javase/tutorial/essential/concurrency/",
            }
        if any(term in prompt for term in ("hash", "collection", "set")):
            return {
                "label": "Java Collections Framework",
                "url": "https://docs.oracle.com/javase/tutorial/collections/",
            }
        if any(term in prompt for term in ("exception", "try-with-resources", "autocloseable")):
            return {
                "label": "Java Exceptions Tutorial",
                "url": "https://docs.oracle.com/javase/tutorial/essential/exceptions/",
            }
        if any(term in prompt for term in ("subclass", "overriding", "constructor", "interface", "final")):
            return {
                "label": "Java Classes and Inheritance Tutorial",
                "url": "https://docs.oracle.com/javase/tutorial/java/IandI/",
            }
        if "string" in prompt:
            return {
                "label": "Java Strings Tutorial",
                "url": "https://docs.oracle.com/javase/tutorial/java/data/strings.html",
            }
        if "array" in prompt:
            return {
                "label": "Java Arrays Tutorial",
                "url": "https://docs.oracle.com/javase/tutorial/java/nutsandbolts/arrays.html",
            }
        return {
            "label": "Java Language Basics Tutorial",
            "url": "https://docs.oracle.com/javase/tutorial/java/nutsandbolts/",
        }

    if topic == "Python":
        if "asyncio.to_thread" in prompt or "to_thread" in prompt:
            return {
                "label": "Python asyncio.to_thread()",
                "url": "https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread",
            }
        if any(term in prompt for term in ("asyncio", "event-loop", "event loop", "coroutine", "cancellederror")):
            return {
                "label": "Python asyncio Documentation",
                "url": "https://docs.python.org/3/library/asyncio.html",
            }
        if "descriptor" in prompt:
            return {
                "label": "Python Descriptor Guide",
                "url": "https://docs.python.org/3/howto/descriptor.html",
            }
        if "gil" in prompt:
            return {
                "label": "Python Glossary: Global Interpreter Lock",
                "url": "https://docs.python.org/3/glossary.html#term-global-interpreter-lock",
            }
        if "process" in prompt:
            return {
                "label": "Python multiprocessing Documentation",
                "url": "https://docs.python.org/3/library/multiprocessing.html",
            }
        if "connection pool" in prompt:
            return {
                "label": "SQLAlchemy Connection Pooling",
                "url": "https://docs.sqlalchemy.org/en/20/core/pooling.html",
            }
        if "mutable default" in prompt or "default argument" in prompt:
            return {
                "label": "Python FAQ: Mutable Default Arguments",
                "url": "https://docs.python.org/3/faq/programming.html#why-are-default-values-shared-between-objects",
            }
        if "shallow copy" in prompt or "copy of a nested" in prompt:
            return {
                "label": "Python copy Module",
                "url": "https://docs.python.org/3/library/copy.html",
            }
        if "type annotation" in prompt:
            return {
                "label": "Python typing Documentation",
                "url": "https://docs.python.org/3/library/typing.html",
            }
        if "context manager" in prompt or "with statement" in prompt:
            return {
                "label": "Python with Statement",
                "url": "https://docs.python.org/3/reference/compound_stmts.html#the-with-statement",
            }
        if "exception" in prompt or "try/except" in prompt:
            return {
                "label": "Python Errors and Exceptions Tutorial",
                "url": "https://docs.python.org/3/tutorial/errors.html",
            }
        if any(term in prompt for term in ("len(", "range(", "print(", "built-in")):
            return {
                "label": "Python Built-in Functions",
                "url": "https://docs.python.org/3/library/functions.html",
            }
        if any(term in prompt for term in ("list", "dictionary", "dict", "generator", "yield")):
            return {
                "label": "Python Data Structures Tutorial",
                "url": "https://docs.python.org/3/tutorial/datastructures.html",
            }
        return {
            "label": "Python Tutorial",
            "url": "https://docs.python.org/3/tutorial/",
        }

    if "index-only scan" in prompt:
        return {
            "label": "PostgreSQL Index-Only Scans",
            "url": "https://www.postgresql.org/docs/current/indexes-index-only-scans.html",
        }
    if any(term in prompt for term in ("mvcc", "visibility", "vacuum", "bloat")):
        return {
            "label": "PostgreSQL MVCC and Vacuuming",
            "url": "https://www.postgresql.org/docs/current/mvcc.html",
        }
    if "statistics" in prompt or "cardinality" in prompt:
        return {
            "label": "PostgreSQL Planner Statistics",
            "url": "https://www.postgresql.org/docs/current/planner-stats.html",
        }
    if "explain" in prompt or "execution plan" in prompt or "query regression" in prompt:
        return {
            "label": "PostgreSQL EXPLAIN",
            "url": "https://www.postgresql.org/docs/current/using-explain.html",
        }
    if "index" in prompt or "indexed" in prompt:
        return {
            "label": "PostgreSQL Indexes",
            "url": "https://www.postgresql.org/docs/current/indexes.html",
        }
    if "null" in prompt or "no value" in prompt:
        return {
            "label": "PostgreSQL Comparison Functions and Operators",
            "url": "https://www.postgresql.org/docs/current/functions-comparison.html",
        }
    if "transaction" in prompt or "rollback" in prompt or "read committed" in prompt:
        return {
            "label": "PostgreSQL Transaction Isolation",
            "url": "https://www.postgresql.org/docs/current/transaction-iso.html",
        }
    if "n+1" in prompt:
        return {
            "label": "SQLAlchemy Relationship Loading",
            "url": "https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html",
        }
    if "aggregate counts" in prompt or "count rows" in prompt:
        return {
            "label": "PostgreSQL Aggregate Functions",
            "url": "https://www.postgresql.org/docs/current/functions-aggregate.html",
        }
    if any(term in prompt for term in ("insert", "update", "command reads")):
        return {
            "label": "PostgreSQL SQL Commands",
            "url": "https://www.postgresql.org/docs/current/sql-commands.html",
        }
    if any(term in prompt for term in ("join", "group", "where", "order", "offset", "pagination", "clause")):
        return {
            "label": "PostgreSQL Queries",
            "url": "https://www.postgresql.org/docs/current/queries.html",
        }
    return {
        "label": "PostgreSQL SQL Tutorial",
        "url": "https://www.postgresql.org/docs/current/tutorial-sql.html",
    }


FUNDING_QUESTIONS = tuple(
    dict(question, source=_question_source(question))
    for question in FUNDING_QUESTIONS
)


def new_shoe() -> List[Card]:
    shoe = [{"rank": rank, "suit": suit} for suit in SUITS for rank in RANKS]
    random.shuffle(shoe)
    return shoe


def _draw_card(state: dict) -> Card:
    if not state["shoe"]:
        state["shoe"] = new_shoe()
    return state["shoe"].pop()


def hand_total(hand: List[Card]) -> int:
    total = sum(
        11 if card["rank"] == "A" else 10 if card["rank"] in ("J", "Q", "K") else int(card["rank"])
        for card in hand
    )
    aces = sum(card["rank"] == "A" for card in hand)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def hand_totals_by_card(hand: List[Card]) -> List[int]:
    return [hand_total(hand[:index + 1]) for index in range(len(hand))]


def _is_blackjack(hand: List[Card]) -> bool:
    return len(hand) == 2 and hand_total(hand) == 21


def player_hands(state: dict) -> List[List[Card]]:
    return [state["player"]] + state.get("split_hands", [])


def active_player_hand(state: dict) -> List[Card]:
    hands = player_hands(state)
    index = state.get("active_hand_index", 0)
    return hands[index] if 0 <= index < len(hands) else hands[0]


def _hand_statuses(state: dict) -> List[str]:
    count = len(player_hands(state))
    statuses = state.setdefault("hand_statuses", ["playing"] * count)
    statuses.extend(["playing"] * (count - len(statuses)))
    return statuses


def can_player_act(state: dict) -> bool:
    if state["phase"] != "playing" or not state.get("dealer_deal_ready", True):
        return False
    index = state.get("active_hand_index", 0)
    statuses = _hand_statuses(state)
    return 0 <= index < len(statuses) and statuses[index] == "playing"


def can_hit_or_stand(state: dict) -> bool:
    return can_player_act(state) and (
        not state.get("split_testing_mode") or state.get("has_split")
    )


def can_split_hand(state: dict) -> bool:
    if (
        not can_player_act(state)
        or state.get("has_split")
        or len(player_hands(state)) != 1
        or state.get("active_hand_index", 0) != 0
        or len(state["player"]) != 2
        or not state.get("wager_debited")
        or state["bet_cents"] <= 0
        or state["balance_cents"] < state["bet_cents"]
    ):
        return False
    return state["player"][0]["rank"] == state["player"][1]["rank"]


def _advance_player_hand(state: dict) -> dict:
    statuses = _hand_statuses(state)
    for index in range(state.get("active_hand_index", 0) + 1, len(statuses)):
        if statuses[index] == "playing":
            state["active_hand_index"] = index
            state["message"] = "Play split hand {}.".format(index + 1)
            return state
    return _finish_after_dealer_play(state)


def _finish_after_dealer_play(state: dict) -> dict:
    hands = player_hands(state)
    statuses = _hand_statuses(state)
    if any(status != "bust" for status in statuses[:len(hands)]):
        while hand_total(state["dealer"]) < 17:
            state["dealer"].append(_draw_card(state))
    dealer_total = hand_total(state["dealer"])

    outcomes = []
    for hand, status in zip(hands, statuses):
        player_total = hand_total(hand)
        if status == "bust" or player_total > 21 or dealer_total > 21:
            outcomes.append("win" if dealer_total > 21 and player_total <= 21 else "loss")
        elif player_total > dealer_total:
            outcomes.append("win")
        elif player_total < dealer_total:
            outcomes.append("loss")
        else:
            outcomes.append("push")
    state["hand_outcomes"] = outcomes

    if len(hands) == 1:
        state["result"] = outcomes[0]
        if outcomes[0] == "win":
            state["message"] = "You win!"
        elif outcomes[0] == "loss":
            state["message"] = (
                "You've gone Bust! The dealer wins this round."
                if statuses[0] == "bust" or hand_total(hands[0]) > 21
                else "The dealer wins this round."
            )
        else:
            state["message"] = "It's a push."
    else:
        state["result"] = outcomes[0] if all(
            outcome == outcomes[0] for outcome in outcomes
        ) else "mixed"
        state["message"] = "Split results: {}".format(
            "; ".join(
                "Hand {}: {}".format(index + 1, outcome)
                for index, outcome in enumerate(outcomes)
            )
        )
    state["phase"] = "finished"
    return state


def split_hand(state: dict) -> dict:
    if not can_split_hand(state):
        state["message"] = (
            "You can split only an opening pair when you can cover the second bet."
        )
        return state

    first_card, second_card = state["player"]
    wager = state["bet_cents"]
    state["balance_cents"] -= wager
    _set_balance_flash(state, -wager, "loss")
    state["bet_cents"] += wager
    state["table_chips"] = {
        denomination: count * 2
        for denomination, count in state["table_chips"].items()
    }
    state["player"] = [first_card, _draw_card(state)]
    state["split_hands"] = [[second_card, _draw_card(state)]]
    state["hand_bets_cents"] = [wager, wager]
    state["hand_statuses"] = ["playing", "playing"]
    state["hand_outcomes"] = []
    state["active_hand_index"] = 0
    state["has_split"] = True
    state["player_blackjack"] = False
    state["result"] = None

    if first_card["rank"] == "A":
        state["hand_statuses"] = ["stood", "stood"]
        return _finish_after_dealer_play(state)

    for index, hand in enumerate(player_hands(state)):
        if hand_total(hand) == 21:
            state["hand_statuses"][index] = "stood"
    if state["hand_statuses"][0] != "playing":
        return _advance_player_hand(state)

    state["message"] = "Split the pair. Play hand 1."
    return state


def new_game_state(
    hosted: bool = False,
    initial_balance_cents: int = INITIAL_BALANCE_CENTS,
) -> dict:
    if initial_balance_cents < 0:
        raise ValueError("Initial balance cannot be negative.")

    state = {
        "hosted": hosted,
        "phase": "ready",
        "result": None,
        "message": "Add to your balance to start playing.",
        "player": [],
        "split_hands": [],
        "active_hand_index": 0,
        "hand_statuses": ["playing"],
        "hand_bets_cents": [],
        "hand_outcomes": [],
        "has_split": False,
        "split_testing_mode": False,
        "dealer": [],
        "player_blackjack": False,
        "balance_cents": initial_balance_cents,
        "bet_cents": 0,
        "table_chips": {},
        "wager_settled": True,
        "wager_debited": False,
        "balance_flash": [],
        "balance_flash_id": 0,
        "cards_exiting": False,
        "dealer_deal_ready": True,
        "result_revealed": False,
        "history_recorded": False,
        "round_history": [],
        "funding_picker_open": False,
        "funding_amount_cents": None,
        "question_open": False,
        "current_question": None,
        "question_feedback": "",
        "question_attempts": 0,
        "summary_open": False,
        "learning_summary": None,
    }
    return state


def open_funding_picker(state: dict) -> dict:
    if state.get("summary_open"):
        state["message"] = "Close the learning summary before continuing."
        return state
    if state["phase"] == "playing":
        state["message"] = "You can't add to your balance during a hand."
        return state
    if state["balance_cents"] >= WAGER_STEP_CENTS:
        state["message"] = (
            "You can add to your balance when it is below the $10 minimum bet."
        )
        return state
    state["funding_picker_open"] = True
    state["funding_amount_cents"] = None
    state["question_open"] = False
    state["current_question"] = None
    state["question_feedback"] = ""
    state["question_attempts"] = 0
    return state


def close_funding_picker(state: dict) -> dict:
    state["funding_picker_open"] = False
    return state


def answer_funding_question(state: dict, answer: Optional[str]) -> dict:
    question = state.get("current_question")
    if not state.get("question_open") or question is None:
        return state
    if answer is None:
        state["question_feedback"] = "Select an answer first."
    elif answer == question["answer"]:
        reward_cents = state["funding_amount_cents"]
        amount = next(
            item
            for item in FUNDING_AMOUNTS
            if item["amount_cents"] == reward_cents
        )
        correct_option = next(
            option for option in question["options"] if option["value"] == answer
        )
        state["balance_cents"] += reward_cents
        state["balance_flash"] = []
        _set_balance_flash(state, reward_cents, "win")
        state["message"] = "Correct! ${:,.0f} added to your balance. Place your bet or deal.".format(
            reward_cents // 100
        )
        state["funding_picker_open"] = False
        state["question_open"] = False
        state["summary_open"] = True
        state["learning_summary"] = {
            "topic": question["topic"],
            "level": amount["level"],
            "prompt": question["prompt"],
            "answer": correct_option["label"],
            "hint": question["hint"],
            "source": question["source"],
            "reward": amount["label"],
        }
        state["current_question"] = None
        state["funding_amount_cents"] = None
        state["question_feedback"] = ""
        state["question_attempts"] = 0
    else:
        state["question_attempts"] += 1
        state["question_feedback"] = "Incorrect. Try again."
    return state


def close_learning_summary(state: dict) -> dict:
    state["summary_open"] = False
    return state


def load_balance(state: dict, amount_cents: int) -> dict:
    if amount_cents not in {
        amount["amount_cents"] for amount in FUNDING_AMOUNTS
    }:
        raise ValueError("Balance additions must use an available reward amount.")
    if state["phase"] == "playing":
        state["message"] = "You can't add to your balance during a hand."
        return state
    if state.get("summary_open"):
        state["message"] = "Close the learning summary before continuing."
        return state
    if (
        state["balance_cents"] >= WAGER_STEP_CENTS
        or not state.get("funding_picker_open")
    ):
        state["message"] = (
            "You can add to your balance when it is below the $10 minimum bet."
        )
        return state
    state["funding_amount_cents"] = amount_cents
    state["current_question"] = random.choice(
        [
            question
            for question in FUNDING_QUESTIONS
            if question["amount_cents"] == amount_cents
        ]
    )
    state["funding_picker_open"] = False
    state["question_open"] = True
    state["question_feedback"] = ""
    state["question_attempts"] = 0
    return state


def place_bet(state: dict, amount_cents: int) -> dict:
    if amount_cents <= 0:
        raise ValueError("Bet chips must have a positive value.")
    if state.get("summary_open"):
        state["message"] = "Close the learning summary before placing a bet."
        return state
    if state["phase"] in ("playing", "finished"):
        state["message"] = "Wait for the hand to clear before placing another bet."
        return state
    if amount_cents > state["balance_cents"] - state["bet_cents"]:
        state["message"] = "Not enough balance for that chip."
        return state
    if amount_cents in CHIP_DENOMINATIONS_CENTS and not can_add_bet_chip_cents(
        state["bet_cents"], state["balance_cents"], amount_cents
    ):
        state["message"] = (
            "That chip would leave too little balance to complete a $10 bet."
        )
        return state
    if (
        state.get("split_testing_mode")
        and state["bet_cents"] + amount_cents > state["balance_cents"] // 2
    ):
        state["message"] = (
            "Split testing needs enough balance for two equal wagers. "
            "Lower your bet or add funds."
        )
        return state
    if state["wager_settled"]:
        state["bet_cents"] = 0
        state["table_chips"] = {}
        state["wager_settled"] = False
        state["wager_debited"] = False
        state["phase"] = "ready"
        state["result"] = None
        state["player"] = []
        state["split_hands"] = []
        state["active_hand_index"] = 0
        state["hand_statuses"] = ["playing"]
        state["hand_bets_cents"] = []
        state["hand_outcomes"] = []
        state["has_split"] = False
        state["dealer"] = []
        state["player_blackjack"] = False

    state["bet_cents"] += amount_cents
    denomination = str(amount_cents)
    state["table_chips"][denomination] = state["table_chips"].get(denomination, 0) + 1
    dollars, cents = divmod(state["bet_cents"], 100)
    bet_amount = (
        "${:,.0f}".format(dollars)
        if not cents
        else "${:,.0f}.{:02d}".format(dollars, cents)
    )
    state["message"] = (
        "Bet {}. Add chips to reach a $10 increment or clear bet.".format(
            bet_amount
        )
        if not is_valid_wager_cents(state["bet_cents"])
        else "Bet {}. Add chips or deal.".format(bet_amount)
    )
    return state


def place_all_in(state: dict) -> dict:
    """Set the largest valid wager the solo player can afford."""
    if state.get("summary_open"):
        state["message"] = "Close the learning summary before placing a bet."
        return state
    if state["phase"] not in ("betting", "ready"):
        state["message"] = "Wait for the hand to clear before placing another bet."
        return state
    available_cents = state["balance_cents"]
    if state.get("split_testing_mode"):
        available_cents //= 2
    wager_cents = max_valid_wager_cents(available_cents)
    if wager_cents <= 0:
        state["message"] = "Balance cannot cover a valid $10 wager."
        return state
    if state["wager_settled"]:
        state["wager_settled"] = False
        state["wager_debited"] = False
        state["phase"] = "ready"
    state["bet_cents"] = wager_cents
    state["table_chips"] = {str(wager_cents): 1}
    amount = "${:,.0f}".format(wager_cents // 100)
    if wager_cents == state["balance_cents"]:
        state["message"] = "All in: {}.".format(amount)
    else:
        remainder = "${:,.0f}".format(
            (state["balance_cents"] - wager_cents) // 100
        )
        state["message"] = "Max bet: {}. {} remains unbet.".format(
            amount, remainder
        )
    return state


def clear_finished_hand(state: dict) -> dict:
    if state["phase"] != "finished":
        return state
    state["player"] = []
    state["split_hands"] = []
    state["active_hand_index"] = 0
    state["hand_statuses"] = ["playing"]
    state["hand_bets_cents"] = []
    state["hand_outcomes"] = []
    state["has_split"] = False
    state["dealer"] = []
    state["player_blackjack"] = False
    state["cards_exiting"] = False
    state["dealer_deal_ready"] = True
    state["phase"] = "ready"
    state["result"] = None
    state["message"] = "Choose chips to set your bet."
    state["result_revealed"] = False
    state["history_recorded"] = False
    state.pop("card_exit_delay_ms", None)
    state.pop("result_reveal_delay_ms", None)
    return state


def reveal_round_result(state: dict) -> dict:
    if state["phase"] != "finished":
        return state
    state["result_revealed"] = True
    if not state.get("history_recorded", False):
        def format_hand(hand: List[Card]) -> str:
            return ", ".join(
                "{}{}".format(card["rank"], card["suit"]) for card in hand
            )

        hands = player_hands(state)
        player_record = (
            "{} ({})".format(format_hand(hands[0]), hand_total(hands[0]))
            if len(hands) == 1
            else "; ".join(
                "Hand {}: {} ({})".format(
                    index + 1, format_hand(hand), hand_total(hand)
                )
                for index, hand in enumerate(hands)
            )
        )
        state.setdefault("round_history", []).append(
            {
                "dealer": "{} ({})".format(
                    format_hand(state["dealer"]), hand_total(state["dealer"])
                ),
                "player": player_record,
                "result": {
                    "win": "Win",
                    "loss": "Loss",
                    "push": "Push",
                    "mixed": "Mixed",
                }[state["result"]],
            }
        )
        state["history_recorded"] = True
    state = settle_bet(state)
    if (
        state["balance_cents"] < WAGER_STEP_CENTS
        and not state.get("question_open")
        and not state.get("funding_picker_open")
    ):
        open_funding_picker(state)
    return state


def clear_round_history(state: dict) -> dict:
    state["round_history"] = []
    return state


def clear_bet(state: dict) -> dict:
    if state["phase"] != "ready" or state["wager_settled"]:
        state["message"] = "You can only clear your bet before the deal."
        return state
    state["bet_cents"] = 0
    state["table_chips"] = {}
    state["wager_settled"] = True
    state["wager_debited"] = False
    state["message"] = "Bet cleared. Your balance is unchanged. Place your bet or deal."
    return state


def settle_bet(state: dict) -> dict:
    if (
        state["phase"] != "finished"
        or state.get("wager_settled", True)
        or not state.get("wager_debited")
    ):
        return state

    if state.get("has_split"):
        stakes = state.get("hand_bets_cents", [])
        outcomes = state.get("hand_outcomes", [])
        if len(stakes) != len(outcomes):
            raise ValueError("Every split hand must have a settled outcome.")
        payout_cents = 0
        flash_cents = 0
        for stake, outcome in zip(stakes, outcomes):
            if outcome == "win":
                payout_cents += stake * 2
                flash_cents += stake
            elif outcome == "push":
                payout_cents += stake
                flash_cents += stake
            elif outcome != "loss":
                raise ValueError("Unknown split-hand result: {}".format(outcome))
        state["balance_cents"] += payout_cents
        if flash_cents:
            _set_balance_flash(state, flash_cents, "win")
    elif state["result"] == "push":
        state["balance_cents"] += state["bet_cents"]
        _set_balance_flash(state, state["bet_cents"], "win")
    elif state["result"] == "win":
        payout_multiplier = 3 if state.get("player_blackjack") else 2
        winnings = state["bet_cents"] * payout_multiplier // 2
        state["balance_cents"] += state["bet_cents"] + winnings
        _set_balance_flash(state, winnings, "win")
    state["bet_cents"] = 0
    state["table_chips"] = {}
    state["wager_settled"] = True
    state["wager_debited"] = False
    return state


def _set_balance_flash(state: dict, amount_cents: int, kind: str) -> None:
    state["balance_flash_id"] = state.get("balance_flash_id", 0) + 1
    state.setdefault("balance_flash", []).append(
        {
            "id": state["balance_flash_id"],
            "amount_cents": amount_cents,
            "kind": kind,
        }
    )


def commit_bet(state: dict) -> dict:
    if state.get("summary_open"):
        state["message"] = "Close the learning summary before dealing."
        return state
    if (
        state["phase"] != "ready"
        or state["wager_settled"]
        or state.get("wager_debited")
        or state["bet_cents"] <= 0
    ):
        state["message"] = "Choose at least one chip before dealing."
        return state
    if not is_valid_wager_cents(state["bet_cents"]):
        state["message"] = "Bets must be in $10 increments."
        return state
    if state["bet_cents"] > state["balance_cents"]:
        state["message"] = "That bet exceeds your balance."
        return state
    state["balance_cents"] -= state["bet_cents"]
    state["wager_debited"] = True
    state["balance_flash"] = []
    _set_balance_flash(state, -state["bet_cents"], "loss")
    return state


def start_round(
    shoe: Optional[List[Card]] = None,
    bank_state: Optional[dict] = None,
    split_testing: bool = False,
) -> dict:
    cards = shoe if shoe and len(shoe) >= 15 else new_shoe()
    split_testing = split_testing or bool(
        bank_state and bank_state.get("split_testing_mode")
    )
    if split_testing:
        matching_eights = [
            index for index, card in enumerate(cards) if card["rank"] == "8"
        ]
        if len(matching_eights) < 2:
            cards = new_shoe()
            matching_eights = [
                index for index, card in enumerate(cards) if card["rank"] == "8"
            ]
        player = []
        for _ in range(2):
            player.append(cards.pop(matching_eights[-1]))
            matching_eights.pop()
    else:
        player = [cards.pop(), cards.pop()]
    state = {
        "shoe": cards,
        "player": player,
        "split_hands": [],
        "active_hand_index": 0,
        "hand_statuses": ["playing"],
        "hand_bets_cents": [],
        "hand_outcomes": [],
        "has_split": False,
        "split_testing_mode": split_testing,
        "dealer": [cards.pop(), cards.pop()],
        "phase": "playing",
        "result": None,
        "message": (
            "Split the pair to begin playing."
            if split_testing
            else "Your move. Hit or stand?"
        ),
        "player_blackjack": False,
        "dealer_deal_ready": False,
        "result_revealed": False,
        "history_recorded": False,
        "bet_cents": 0,
    }
    if bank_state is not None:
        for key in (
            "balance_cents",
            "bet_cents",
            "table_chips",
            "wager_settled",
            "wager_debited",
            "balance_flash",
            "balance_flash_id",
            "round_history",
            "funding_picker_open",
            "funding_amount_cents",
            "question_open",
            "current_question",
            "question_feedback",
            "question_attempts",
            "summary_open",
            "learning_summary",
        ):
            defaults = {
                "round_history": [],
                "funding_picker_open": False,
                "funding_amount_cents": None,
                "question_open": False,
                "current_question": None,
                "question_feedback": "",
                "question_attempts": 0,
                "summary_open": False,
                "learning_summary": None,
            }
            state[key] = bank_state.get(key, defaults.get(key))

    state["hand_bets_cents"] = [state["bet_cents"]]
    player_natural = _is_blackjack(state["player"])
    dealer_natural = _is_blackjack(state["dealer"])
    state["player_blackjack"] = player_natural
    if player_natural or (dealer_natural and not split_testing):
        state["phase"] = "finished"
        if player_natural and dealer_natural:
            state["result"] = "push"
            state["message"] = "Both have blackjack. It's a push."
        elif player_natural:
            state["result"] = "win"
            state["message"] = "You've got Blackjack! You win."
        else:
            state["result"] = "loss"
            state["message"] = "The dealer has blackjack."
    return state


def hit(state: dict) -> dict:
    if not can_hit_or_stand(state):
        return state
    index = state.get("active_hand_index", 0)
    hand = active_player_hand(state)
    hand.append(_draw_card(state))
    total = hand_total(hand)
    if total > 21:
        _hand_statuses(state)[index] = "bust"
        return _advance_player_hand(state)
    elif total == 21:
        _hand_statuses(state)[index] = "stood"
        return _advance_player_hand(state)
    return state


def stand(state: dict) -> dict:
    if can_hit_or_stand(state):
        index = state.get("active_hand_index", 0)
        _hand_statuses(state)[index] = "stood"
        return _advance_player_hand(state)
    return state
