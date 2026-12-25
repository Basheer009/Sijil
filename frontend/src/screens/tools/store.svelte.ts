/* Which tool is open on the Tools page; '' is the list. */
class Shelf {
  key = $state('');
  /** What the caller asked it to open on: a folder, say. */
  given = $state<Record<string, any>>({});
}

export const shelf = new Shelf();
