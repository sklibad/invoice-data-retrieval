# invoice-data-retrieval

pravidla

Druh energie se určuje pomocí míry převládajících charakteristických slov pro konrétní druh energie. Vypočítává se poměr četností textových řetězců mezi jednotlivými druhy energií a všemi energiemi. 

Elektřina:
  - slovo začínající "elektřin"
  - vyskytující se textový řetězec "el. energie", případně "el.energie"

Plyn:
  - slovo "plyn"
  - slovní spojení "zemní plyn"
  - název jednotek "bm3" nebo "bm³"

Teplo:
  - název jednotek "gj"
  - slovo začínající "tepl"
  - slovo začínající "tepel"
