import hashlib
import re
import textwrap


ASCII_ART_TEMPLATES = {
    "cat": {
        "default": r"""
 /\_/\\
( o.o )
 > ^ <
""".strip("\n"),
        "minimal": r"""
/\_/\\
(='.'=)
""".strip("\n"),
        "cute": r"""
 /\_/\\
( =^.^= )
 (\")_(\")
""".strip("\n"),
        "wide": r"""
 |\---/|
 | o_o |
  \_^_/
 /     \\
(/_/ \_\\)
""".strip("\n"),
    },
    "dog": {
        "default": r"""
 / \__
(    @\___
 /         O
/   (_____/
/_____/   U
""".strip("\n"),
        "minimal": r"""
/^-----^\\
V  o o  V
 |  Y  |
  || ||
""".strip("\n"),
        "cute": r"""
 / \__
(    ^@\___
 /         O
/   (_____/
/_____/   U
""".strip("\n"),
    },
    "dragon": {
        "default": r"""
                 /           
        / \  //\\
 |\___/|      \\//
 /0  0  \__   //
/     /  \/_ //
@_^_@'/   \/_//
//_^_/     \/
( //) |        \\
( / /) _| /   )  \\
( // /) '/,_ _/    \\
(( // )) ,-{        \\
(( /// ))  '/\      \\
 (( / ))     ._\    \\
  ||||        \_\    \\
  ||||          \_\
""".strip("\n"),
        "wide": r"""
                           / \  //\\
             |\___/|      /   \//  .\\
             /O  O  \__  /    //  | \ \\
            /     /  \/_/    //   |  \  \\
            @___@'    \/_   //    |   \   \\
               |       \/_ //     |    \    \\
               |        \///      |     \     \\
""".strip("\n"),
    },
    "owl": {
        "default": r"""
 ,_,
(O,O)
(   )
 "-"-
""".strip("\n"),
        "cute": r"""
 ,_,
(o,o)
{`"'}
-"-"-
""".strip("\n"),
    },
    "robot": {
        "default": r"""
   [::::]
  | .  . |
  |  --  |
  | [__] |
 /|______|\\
/_/ /  \ \_\\
""".strip("\n"),
        "minimal": r"""
 [oo]
/|__|\\
 /  \\
""".strip("\n"),
        "wide": r"""
   .----------------.
  / .--------------. \\
 | |   .--------.   | |
 | |   | .----. |   | |
 | |   | | [] | |   | |
 | |   | '----' |   | |
  \ '--------------' /
   '----------------'
""".strip("\n"),
    },
    "tree": {
        "default": r"""
    /\\
   /**\\
  /****\\
 /******\\
    ||
    ||
""".strip("\n"),
        "minimal": r"""
  /\\
 /__\\
  ||
""".strip("\n"),
    },
    "heart": {
        "default": r"""
  **   **
 ****** **
***********
 *********
   *****
    ***
     *
""".strip("\n"),
        "cute": r"""
 **   **
*********
 ********
  ******
   ****
    **
""".strip("\n"),
    },
    "flower": {
        "default": r"""
   .-.
 .'   '.
 :  .  :
  '. .'
    |
  \ | /
   \|/
    '
""".strip("\n"),
        "cute": r"""
  .-.
 (   )
  `-'
   |
 \ | /
  \|/
   '
""".strip("\n"),
    },
    "coffee": {
        "default": r"""
  ( (
   ) )
........
|      |]
\      /
 `----'
""".strip("\n"),
        "minimal": r"""
 ( (
  ) )
 [__]
""".strip("\n"),
    },
        "pizza": {
                "default": r"""
            .-''''-.
        .'  o  o  '.
     / o  .--.  o \
    |   .'____'.   |
    | o |(____)| o |
     \  '------'  /
        '.  o  o  .'
            '-.__.-'
""".strip("\n"),
                "minimal": r"""
     /\
    /oo\\
 /_--_\\
 \____/
""".strip("\n"),
                "wide": r"""
                     .-''''''''-.
                .-'  o  o  o   '-.
            .' o   .------.   o '.
         /    o /  ____  \ o    \
        |  o   |  (____)  |   o  |
        |    o  \        /  o    |
         \ o     '------'     o /
            '.   o   o  o   o   .'
                '-._o__o__o__o_.-'
""".strip("\n"),
        },
        "burger": {
                "default": r"""
            .-''''''-.
        .'  .--.    '.
     /  .'____'.    \
    |  / ______ \    |
    |  ||______||    |
    |  |  ____  |    |
     \  '------'   /
        '._------_.'
""".strip("\n"),
                "minimal": r"""
     ______
    /_====_\\
    |------|
    '------'
""".strip("\n"),
        },
        "donut": {
                "default": r"""
            .-''''-.
        .' .--. '.
     /  /    \  \
    |  | .--. |  |
    |  | '--' |  |
     \  \____/  /
        '.      .'
            '-..-'
""".strip("\n"),
        },
        "cake": {
                "default": r"""
                 ,,,
                 |||
            .-====-.
         / .--.   \
        / /____\   \
        | |####|   |
        | |####|   |
        | |____|   |
        '---------' 
""".strip("\n"),
        },
        "icecream": {
                "default": r"""
             .-~~-.
         .'  ..  '.
        (  (____)  )
         '.______.'
                \  /
                 \/
                 /\
                /__\\
""".strip("\n"),
        },
        "sushi": {
                "default": r"""
            .--------.
         / .------. \
        | |  ()() | |
        | |  ==== | |
        | |______| |
         \________/
""".strip("\n"),
        },
        "ramen": {
                "default": r"""
             __________
         .' ________ '.
        /  / ~~~~~~ \  \
     |  |  o  o   |  |
     |  | ~~~~~~  |  |
        \  \______/  /
         '._.____._.'
""".strip("\n"),
        },
    "iguana": {
        "default": r"""
      __..--''``---....___   _..._    __
    /// //_.-'    .-/\";  `        ``<._  ``.''_ `. / // /
   ///_.-' _..--.'_    \                    `( ) ) // //
   / (_..-' // (< _     ;_..__               ; `' / ///
    / // // //  `-._,_)' // / ``--...____..-' /// / //
""".strip("\n"),
        "minimal": r"""
  __
 /o \\
 \__/
 /  \\
""".strip("\n"),
    },
    "fox": {
        "default": r"""
 /\   /\\
((ovo))
():::() 
 VV-VV
""".strip("\n"),
        "cute": r"""
 /\_/\\
( o.o )
 > ^ <
 /   \\
""".strip("\n"),
    },
    "bird": {
        "default": r"""
  ,_,
 (o<
 //\\
 V_/_
""".strip("\n"),
        "minimal": r"""
 ,_,
(o )>
 / \\
""".strip("\n"),
    },
    "fish": {
        "default": r"""
    /`-._
   /     '-.
  /  .-""-. \\
 |  /  o o\ |
 |  \  -- / |
  \  '-..-' /
   '-.___.-'
""".strip("\n"),
        "minimal": r"""
><(((('>
""".strip("\n"),
    },
    "rocket": {
        "default": r"""
   /\\
   ||
   ||
  /==\\
  |  |
  |  |
 /____\\
  /::\\
  '::'
""".strip("\n"),
        "wide": r"""
        /\\
       /  \\
      /++++\\
      |    |
      |NASA|
      |    |
     /| |  |\\
    /_|_|__|_\\
       /_/\\_\\
""".strip("\n"),
    },
    "ghost": {
        "default": r"""
 .-. 
(o o)
| O \\
|   |
'~~~'
""".strip("\n"),
        "cute": r"""
 .-.
(o o)
| O \\
|   |
'~~~'
""".strip("\n"),
    },
    "skull": {
        "default": r"""
 .-.
(o.o)
|=X=|
|___|
""".strip("\n"),
        "minimal": r"""
 .-.
(x x)
 |_| 
""".strip("\n"),
    },
    "castle": {
        "default": r"""
 |>>>                    |>>>
 |                        |
_|________________________|_
|  []   []   []   []   []  |
|                          |
|   []   []   []   []     |
|__________________________|
""".strip("\n"),
    },
    "mansion": {
        "default": r"""
            ______________________________
           /|                            |\
          /_|____________________________|_\\
         |   |  []  []  []  []  []  []  |   |
         |   |                          |   |
         |   |  []  []  __  []  []  []  |   |
         |   |        |    |            |   |
         |   |        |____|            |   |
         |   |   ___            ___     |   |
         |   |  |   |          |   |    |   |
         |___|__|___|__________|___|____|___|
           /_/                        \_\\
""".strip("\n"),
        "wide": r"""
                    ______________________________________________
                   /|                                            |\\
                  /_|____________________________________________|_\\
                 |   |   []   []   []   []   []   []   []   []  |   |
                 |   |                                            |   |
                 |   |   []   []   []    ____    []   []   []    |   |
                 |   |                 .-'    '-.                |   |
                 |   |                /  .--.    \\               |   |
                 |   |   []   []     |  |    |   |    []   []    |   |
                 |   |               |  |____|   |               |   |
                 |   |   ___          \\        //       ___      |   |
                 |   |  |   |          '------'       |   |      |   |
                 |___|__|___|__________________________|___|______|___|
                    /_/                                      \_\\
""".strip("\n"),
        "minimal": r"""
    /^^^^^^\\
   /_/[] []_\\
   |   __   |
   |__|  |__|
""".strip("\n"),
    },
    "house": {
        "default": r"""
       /\\
      /  \\
     /____\\
    | .--. |
    | |  | |
    | |__| |
    |______|
""".strip("\n"),
        "minimal": r"""
  /\\
 /__\\
 |[]|
 |__|
""".strip("\n"),
    },
    "cabin": {
        "default": r"""
      /\\
     /--\\
    /____\\
    | []  |
    |  _  |
    | | | |
    |_|_|_|
""".strip("\n"),
    },
    "apartment": {
        "default": r"""
    __________________
   | []  []  []  [] |
   | []  []  []  [] |
   | []  []  []  [] |
   | []  []  []  [] |
   |_______[]_______|
""".strip("\n"),
    },
    "lighthouse": {
        "default": r"""
         .
        /_\\
        | |
       /| |\\
      /_| |_\\
        | |
        | |
       /___\\
   ~~~~~~~~~~~~~
""".strip("\n"),
    },
    "bridge": {
        "default": r"""
      |\          /|
      | \        / |
======|==\______/==|======
      |  /      \  |
      | /        \ |
      |/          \|
""".strip("\n"),
    },
    "ship": {
        "default": r"""
      |    |    |
     )_)  )_)  )_)
    )___))___))___)\\
   )____)____)_____)\\
 _____|____|____|____\\__
---------\                   /
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
""".strip("\n"),
    },
    "star": {
        "default": r"""
    /\\
   /  \\
\\  /\\  /
 \\/  \\/
 /\\    /\\
/  \\  //  \\
    \\/
""".strip("\n"),
        "minimal": r"""
  /\\
 <  >
  \\/
""".strip("\n"),
    },
    "moon": {
        "default": r"""
   _..._   
 .:::::::. 
:::::::::: 
`::::::::' 
  `'::'`   
""".strip("\n"),
    },
    "car": {
        "default": r"""
      ______
  ___/|_||_\\`.__
 (   _    _ _\\
 =`-(_)--(_)-'
""".strip("\n"),
    },
    "bus": {
        "default": r"""
  ______________________
 | [] [] [] [] [] []  |\\
 |____________________|_\\
   O--O--O--O--O--O
""".strip("\n"),
    },
    "truck": {
        "default": r"""
      _____________
 ____/[][][][][] /|_
| _ _ _ _ _ _ _ |   |
='-()--------()-'---'
""".strip("\n"),
    },
    "train": {
        "default": r"""
      ___      __________
  ___|[_]|____|[] [] [] |__
 |_________________________|
    O-O              O-O
""".strip("\n"),
    },
    "airplane": {
        "default": r"""
          __|__
-----@--@--(_)--@--@-----
            / \\
""".strip("\n"),
    },
    "helicopter": {
        "default": r"""
       -----|-----
      /     |     \\
   __/______|______\\__
  /  _  _  _  _  _   _ \\
  \_/ \/ \/ \/ \/ \_/
        /_\\
""".strip("\n"),
    },
    "bicycle": {
        "default": r"""
    __o
  _ \<,_
 (_)/ (_)
""".strip("\n"),
    },
    "motorcycle": {
        "default": r"""
    __o
  _`\\<,_
 (*)/ (*)
""".strip("\n"),
    },
    "submarine": {
        "default": r"""
        |\\
   ____|_\\____
  /  _   _   _ \\
 |  (_) (_) (_) |
  \_____________/
~~~~/ /~~~~~~~\\ \\
""".strip("\n"),
    },
    "mountain": {
        "default": r"""
           /\\
      /\\  /  \\
     /  \\/ /\\ \\
    / /\\  /  \\ \\
___/____\\/____\\___
""".strip("\n"),
    },
    "volcano": {
        "default": r"""
           /\\
          /  \\
         / /\\ \\
        /_/  \\_\\
          ||||
        .-====-.
""".strip("\n"),
    },
    "cloud": {
        "default": r"""
      .--.
   .-(    ).
  (___.__)__)
""".strip("\n"),
    },
    "sun": {
        "default": r"""
   \   |   /
    .-*-.
 -- ( * ) --
    `-*-'
   /   |   \\
""".strip("\n"),
    },
    "rain": {
        "default": r"""
     .--.
  .-(    ).
 (___.__)__)
  ' ' ' ' '
 ' ' ' ' ' 
""".strip("\n"),
    },
    "snowflake": {
        "default": r"""
    \ | /
  '-.***.-'
 --***+***--
  .-'***'-.
    / | \\
""".strip("\n"),
    },
    "tent": {
        "default": r"""
       /\\
      /  \\
     /____\\
    /\    /\\
   /  \\  /  \\
""".strip("\n"),
    },
    "campfire": {
        "default": r"""
      (  )
     (    )
    (      )
      )  (
     /_/\\_\\
      /\\/
""".strip("\n"),
    },
    "sword": {
        "default": r"""
        /\\
        ||
        ||
        ||
       _||_
      /_==_\\
        /\\
""".strip("\n"),
    },
    "shield": {
        "default": r"""
      .-^^-.
     / .--. \\
    / /    \\ \\
    | |    | |
    \\ \\__/ / /
     '\\____//'
""".strip("\n"),
    },
    "crown": {
        "default": r"""
   _/\_   _/\_   _/\_
  /    \ /    \ /    \\
  \____/ \____/ \____/
  /__________________\\
""".strip("\n"),
    },
    "alien": {
                "default": r'''
    .-"""-.
   / .===. \\
   \/ 6 6 \/
   ( \___/ )
___ooo__V__ooo___
'''.strip("\n"),
    },
    "trophy": {
                "default": r'''
      ___________
     '._==_==_=_.'
     .-\:      /-.
    | (|:.     |) |
     '-|:.     |-'
       \::.    /
        '::. .'
          ) (
        _.' '._
       `"""""""`
'''.strip("\n"),
    },
    "gift": {
        "default": r"""
      .--------.
     / .------. \\
    / /        \\ \\
    | |   ()   | |
 _  | |        | |  _
( ) | '--------' | ( )
 '  '------------'  '
""".strip("\n"),
    },
    "book": {
        "default": r"""
     _________
    / _______/\\
   / /______\\ \\
  /__________\\/|
  |  _ _ _ _  | |
  | | | | | | | |
  |_|_|_|_|_| |_| 
""".strip("\n"),
    },
    "music": {
        "default": r"""
      _
     / |
    /  |
   |  _|
   | |
   |_|  o
     | o
     |o
""".strip("\n"),
    },
    "piano": {
        "default": r"""
  ______________________
 |  | | | | | | | | |  |
 |  |_|_|_|_|_|_|_|_|  |
 |_____________________|
""".strip("\n"),
    },
    "keyboard": {
        "default": r"""
  .--------------------.
  | [] [] [] [] [] [] |
  | [] [] [] [] [] [] |
  '--------------------'
""".strip("\n"),
    },
    "computer": {
        "default": r"""
     __________________
    |  __        __   |
    | |  |      |  |  |
    | |__|      |__|  |
    |_________________|
          |      |
         /________\\
""".strip("\n"),
    },
    "terminal": {
        "default": r"""
   .------------------.
   | > iguana_        |
   | $ █              |
   '------------------'
""".strip("\n"),
        "boxed": r"""
+----------------------+
| > terminal_          |
| $ █                  |
+----------------------+
""".strip("\n"),
    },
    "controller": {
        "default": r"""
    .-========-.
   /  _  __  _  \\
  |  ( )(  )( ) |
  |      /\\     |
   \\    \/    //
    '-.____.-'
""".strip("\n"),
    },
    "dice": {
        "default": r"""
    .-------.
   /       /|
  /   *   / |
 .-------.  |
 | *   * |  /
 |   *   | /
 '-------'
""".strip("\n"),
    },
    "anchor": {
        "default": r"""
        .
        |
      .-o-.
        |
        |
      __|__
     /  |  \\
    /___|___\\
""".strip("\n"),
    },
    "palm": {
        "default": r"""
      \  |  /
       \ | /
    --- *** ---
        |||
        |||
       _|||_
""".strip("\n"),
    },
    "rabbit": {
        "default": r"""
 (\_/)
 (o.o)
 /|_|\\
""".strip("\n"),
        "cute": r"""
 (\_/)
 (='.'=)
 (")_(")
""".strip("\n"),
    },
    "bear": {
        "default": r"""
 /\___/\\
(  o o  )
/   *   \\
\\__\_/__/
""".strip("\n"),
    },
    "horse": {
        "default": r"""
   ,//) \\
  // //  \\
 // //    \\
||  ||     )
 \\_//____/
""".strip("\n"),
    },
    "penguin": {
        "default": r"""
   _~_
  (o o)
 /  V  \\
/(  _  )\\
  ^^ ^^
""".strip("\n"),
    },
}


ASCII_SUBJECT_KEYWORDS = {
    "cat": ["cat", "kitten", "kitty"],
    "dog": ["dog", "puppy", "hound"],
    "dragon": ["dragon", "wyvern"],
    "owl": ["owl"],
    "robot": ["robot", "android", "bot"],
    "tree": ["tree", "oak", "pine"],
    "heart": ["heart", "love"],
    "flower": ["flower", "rose", "tulip", "daisy"],
    "coffee": ["coffee", "cup", "mug"],
    "pizza": ["pizza", "pepperoni", "slice"],
    "burger": ["burger", "hamburger", "cheeseburger"],
    "donut": ["donut", "doughnut"],
    "cake": ["cake", "cupcake"],
    "icecream": ["ice cream", "icecream", "cone", "gelato"],
    "sushi": ["sushi", "maki", "nigiri"],
    "ramen": ["ramen", "noodles", "noodle bowl"],
    "iguana": ["iguana", "lizard", "reptile"],
    "fox": ["fox", "vixen"],
    "bird": ["bird", "sparrow", "crow"],
    "fish": ["fish", "shark", "whale"],
    "rocket": ["rocket", "spaceship"],
    "ghost": ["ghost", "spirit"],
    "skull": ["skull", "bones"],
    "castle": ["castle", "fortress", "tower"],
    "mansion": ["mansion", "manor", "villa", "estate"],
    "house": ["house", "home"],
    "cabin": ["cabin", "hut", "lodge"],
    "apartment": ["apartment", "flat", "block"],
    "lighthouse": ["lighthouse"],
    "bridge": ["bridge"],
    "ship": ["boat", "sailboat", "ship"],
    "star": ["star"],
    "moon": ["moon", "luna"],
    "car": ["car", "sedan", "coupe"],
    "bus": ["bus"],
    "truck": ["truck", "lorry"],
    "train": ["train", "locomotive"],
    "airplane": ["airplane", "plane", "jet", "aircraft"],
    "helicopter": ["helicopter", "chopper"],
    "bicycle": ["bicycle", "bike", "cycle"],
    "motorcycle": ["motorcycle", "motorbike"],
    "submarine": ["submarine", "sub"],
    "mountain": ["mountain", "peak"],
    "volcano": ["volcano"],
    "cloud": ["cloud"],
    "sun": ["sun"],
    "rain": ["rain", "raincloud"],
    "snowflake": ["snowflake", "snow"],
    "tent": ["tent"],
    "campfire": ["campfire", "fire"],
    "sword": ["sword", "blade"],
    "shield": ["shield"],
    "crown": ["crown"],
    "alien": ["alien", "ufo alien"],
    "trophy": ["trophy", "cup"],
    "gift": ["gift", "present"],
    "book": ["book"],
    "music": ["music", "note"],
    "piano": ["piano"],
    "keyboard": ["keyboard"],
    "computer": ["computer", "monitor", "screen", "pc"],
    "terminal": ["terminal", "console", "shell"],
    "controller": ["controller", "gamepad"],
    "dice": ["dice", "die"],
    "anchor": ["anchor"],
    "palm": ["palm", "palm tree"],
    "rabbit": ["rabbit", "bunny", "hare"],
    "bear": ["bear"],
    "horse": ["horse"],
    "penguin": ["penguin"],
}

ASCII_STYLE_WORDS = {"minimal", "cute", "wide", "boxed", "diagram", "logo", "banner", "auto"}
ASCII_DIAGRAM_KEYWORDS = {"diagram", "flow", "flowchart", "workflow", "pipeline", "process", "architecture", "sequence", "network", "stack"}
ASCII_LOGO_KEYWORDS = {"logo", "banner", "terminal logo", "boxed logo"}
ASCII_PROCEDURAL_THEME_KEYWORDS = {
    "cityscape": {"city", "skyline", "cyberpunk", "downtown", "metropolis", "building", "buildings"},
    "landscape": {"landscape", "forest", "field", "hills", "meadow", "valley", "nature", "garden"},
    "ocean": {"ocean", "sea", "wave", "waves", "beach", "coast", "shore", "water"},
    "space": {"space", "galaxy", "nebula", "cosmos", "planet", "stars", "universe", "moonlight"},
    "abstract": {"abstract", "spiral", "pattern", "geometric", "geometry", "mandala", "fractal", "vortex"},
}
ASCII_DIAGRAM_STOPWORDS = {
    "a",
    "an",
    "and",
    "art",
    "ascii",
    "as",
    "box",
    "boxed",
    "create",
    "cute",
    "diagram",
    "draw",
    "for",
    "generate",
    "logo",
    "make",
    "minimal",
    "of",
    "please",
    "show",
    "terminal",
    "text",
    "the",
    "wide",
}


def normalize_ascii_art_prompt(prompt):
    normalized_prompt = str(prompt or "").strip()
    if not normalized_prompt:
        return "Iguana"

    normalized_prompt = re.sub(r"(?i)^(?:please\s+)?(?:make|draw|create|generate|show|give)\s+(?:me\s+)?", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)^(?:an?|the)\s+(?:image|picture|drawing|artwork|render)\s+of\s+", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)^(?:image|picture|drawing|artwork|render)\s+of\s+", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)\b(?:in|using|as)\s+ascii(?:\s+art|\s+artwork)?\b", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)\b(?:ascii\s+art|ascii\s+artwork|terminal\s+art|text\s+art)\b", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)\bplease\b", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)^of\s+", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"(?i)^(?:an?|the)\s+", "", normalized_prompt).strip()
    normalized_prompt = re.sub(r"\s+", " ", normalized_prompt).strip()
    normalized_prompt = normalized_prompt.strip("?.! ")
    return normalized_prompt or "Iguana"


def infer_ascii_art_subject(normalized_prompt):
    lowered_prompt = normalized_prompt.lower()
    for subject_name, keywords in ASCII_SUBJECT_KEYWORDS.items():
        if any(keyword in lowered_prompt for keyword in keywords):
            return subject_name
    return ""


def infer_ascii_art_mode(normalized_prompt, style):
    lowered_prompt = normalized_prompt.lower()
    normalized_style = str(style or "auto").strip().lower() or "auto"
    if normalized_style == "diagram":
        return "diagram"
    if normalized_style == "logo":
        return "logo"
    if any(keyword in lowered_prompt for keyword in ASCII_DIAGRAM_KEYWORDS):
        return "diagram"
    if any(keyword in lowered_prompt for keyword in ASCII_LOGO_KEYWORDS):
        return "logo"
    return "art"


def build_outer_box(lines, title=""):
    normalized_lines = [line.rstrip() for line in lines] or [""]
    content_width = max(len(line) for line in normalized_lines)
    title_text = f" {title.strip()} " if title else ""
    top_fill = max(content_width + 2, len(title_text))
    if title_text:
        top_border = "+" + title_text + "-" * (top_fill - len(title_text)) + "+"
    else:
        top_border = "+" + "-" * top_fill + "+"
    bottom_border = "+" + "-" * top_fill + "+"
    body_lines = ["| " + line.ljust(top_fill - 2) + " |" for line in normalized_lines]
    return "\n".join([top_border, *body_lines, bottom_border])


def build_ascii_banner(text, width=48):
    safe_width = max(24, min(int(width or 48), 72))
    cleaned_text = re.sub(r"[^A-Za-z0-9 ]+", " ", text.upper())
    cleaned_text = re.sub(r"\s+", " ", cleaned_text).strip() or "IGUANA"
    wrapped_lines = textwrap.wrap(cleaned_text, width=max(12, safe_width - 6))[:4]

    top = "." + "-" * (safe_width - 2) + "."
    bottom = "'" + "-" * (safe_width - 2) + "'"
    output_lines = [top, "|" + " ASCII ARTWORK ".center(safe_width - 2) + "|"]
    output_lines.append("|" + ("*" * max(6, min(18, safe_width - 8))).center(safe_width - 2) + "|")
    for line in wrapped_lines:
        output_lines.append("|" + line.center(safe_width - 2) + "|")
    output_lines.append(bottom)
    return "\n".join(output_lines)


def build_terminal_logo(text, width=48, boxed=True):
    safe_width = max(28, min(int(width or 48), 72))
    cleaned_text = re.sub(r"[^A-Za-z0-9 ]+", " ", text.upper())
    cleaned_text = re.sub(r"\s+", " ", cleaned_text).strip() or "IGUANA"
    wrapped_lines = textwrap.wrap(cleaned_text, width=max(12, safe_width - 10))[:3]
    logo_lines = [":: " + line.center(max(12, safe_width - 10)) + " ::" for line in wrapped_lines]
    logo_lines.insert(0, "[ TERMINAL LOGO ]".center(max(len(line) for line in logo_lines) if logo_lines else safe_width - 4))
    if boxed:
        return build_outer_box(logo_lines, title="TERMINAL LOGO")
    return "\n".join(logo_lines)


def extract_diagram_labels(text, max_labels=3):
    cleaned_text = re.sub(r"(?i)\b(?:terminal\s+logo|ascii\s+art|ascii\s+artwork|text\s+art)\b", " ", text)
    segments = [
        re.sub(r"[^A-Za-z0-9 ]+", " ", segment).strip()
        for segment in re.split(r"(?i)\s*(?:->|=>| then | to |,| and )\s*", cleaned_text)
    ]
    labels = [segment.upper()[:16].strip() for segment in segments if segment.strip()]
    labels = [label for label in labels if label]
    if len(labels) >= 2:
        return labels[:max_labels]

    tokens = [
        token.upper()[:14]
        for token in re.findall(r"[A-Za-z0-9]+", cleaned_text)
        if token.lower() not in ASCII_DIAGRAM_STOPWORDS
    ]
    deduped = []
    for token in tokens:
        if token not in deduped:
            deduped.append(token)
        if len(deduped) >= max_labels:
            break

    if not deduped:
        deduped = ["INPUT", "PROCESS", "OUTPUT"]
    elif len(deduped) == 1:
        deduped.extend(["PROCESS", "OUTPUT"])
    elif len(deduped) == 2:
        deduped.append("OUTPUT")

    return deduped[:max_labels]


def build_ascii_diagram(text, width=48, boxed=False):
    labels = extract_diagram_labels(text)
    inner_width = max(8, min(16, max(len(label) for label in labels)))

    def build_box_lines(label):
        return [
            "+" + "-" * (inner_width + 2) + "+",
            "| " + label.center(inner_width) + " |",
            "+" + "-" * (inner_width + 2) + "+",
        ]

    boxes = [build_box_lines(label) for label in labels]
    horizontal_width = len(labels) * (inner_width + 4) + max(0, len(labels) - 1) * 5
    diagram_lines = []
    if horizontal_width <= max(32, min(int(width or 48), 72)):
        for row_index in range(3):
            row_parts = []
            for box_index, box_lines in enumerate(boxes):
                row_parts.append(box_lines[row_index])
                if box_index < len(boxes) - 1:
                    row_parts.append(" --> " if row_index == 1 else "     ")
            diagram_lines.append("".join(row_parts))
    else:
        for box_index, box_lines in enumerate(boxes):
            diagram_lines.extend(box_lines)
            if box_index < len(boxes) - 1:
                diagram_lines.append("      |")
                diagram_lines.append("      v")

    if boxed:
        return build_outer_box(diagram_lines, title="ASCII DIAGRAM")
    return "\n".join(diagram_lines)


def build_deterministic_sequence(seed_text, count, modulus):
    safe_modulus = max(1, int(modulus))
    digest = hashlib.sha256(seed_text.encode("utf-8", errors="replace")).digest()
    values = []
    index = 0
    while len(values) < count:
        if index >= len(digest):
            digest = hashlib.sha256(digest).digest()
            index = 0
        values.append(digest[index] % safe_modulus)
        index += 1
    return values


def infer_procedural_ascii_theme(normalized_prompt):
    lowered_prompt = normalized_prompt.lower()
    for theme_name, keywords in ASCII_PROCEDURAL_THEME_KEYWORDS.items():
        if any(keyword in lowered_prompt for keyword in keywords):
            return theme_name
    return "abstract"


def build_ascii_cityscape(text, width=48):
    safe_width = max(32, min(int(width or 48), 72))
    sequence = build_deterministic_sequence(text + "|city", 48, 11)
    horizon = 11
    canvas = [[" " for _ in range(safe_width)] for _ in range(horizon + 1)]

    moon_x = 3 + sequence[0] % max(6, safe_width // 4)
    canvas[1][moon_x] = "("
    if moon_x + 1 < safe_width:
        canvas[1][moon_x + 1] = ")"

    building_left = 0
    building_index = 0
    while building_left < safe_width:
        building_width = 4 + sequence[(building_index * 2 + 1) % len(sequence)] % 6
        building_height = 3 + sequence[(building_index * 2 + 2) % len(sequence)] % 7
        building_right = min(safe_width, building_left + building_width)
        roof_char = "_" if building_index % 3 else "^"
        for x_pos in range(building_left, building_right):
            canvas[horizon - building_height][x_pos] = roof_char
        for y_pos in range(horizon - building_height + 1, horizon):
            for x_pos in range(building_left, building_right):
                edge = x_pos in {building_left, building_right - 1}
                if edge:
                    canvas[y_pos][x_pos] = "|"
                else:
                    window_value = sequence[(x_pos + y_pos + building_index) % len(sequence)]
                    canvas[y_pos][x_pos] = "[]"[(x_pos + y_pos) % 2] if window_value % 4 == 0 else " "
        building_left = building_right
        building_index += 1

    canvas[horizon] = list("=" * safe_width)
    return "\n".join("".join(row).rstrip() for row in canvas)


def build_ascii_landscape(text, width=48):
    safe_width = max(32, min(int(width or 48), 72))
    sequence = build_deterministic_sequence(text + "|land", 64, 9)
    lines = [list(" " * safe_width) for _ in range(11)]

    sun_x = safe_width - 8 - sequence[0] % 8
    for offset, char in enumerate("\\ | /"):
        if char != " " and 0 <= sun_x + offset - 2 < safe_width:
            lines[0][sun_x + offset - 2] = char
    for offset, char in enumerate(".-*-." ):
        if 0 <= sun_x + offset - 2 < safe_width:
            lines[1][sun_x + offset - 2] = char

    peaks = [safe_width // 6, safe_width // 2, (safe_width * 5) // 6]
    peak_heights = [3 + sequence[1] % 2, 5 + sequence[2] % 2, 4 + sequence[3] % 2]
    for peak_x, peak_height in zip(peaks, peak_heights):
        for step in range(peak_height):
            left = max(0, peak_x - step)
            right = min(safe_width - 1, peak_x + step)
            row = 6 - peak_height + step + 1
            lines[row][left] = "/"
            lines[row][right] = "\\"
            for fill_x in range(left + 1, right):
                lines[row][fill_x] = "_" if step == peak_height - 1 else " "

    for tree_index in range(4):
        trunk_x = 4 + tree_index * max(6, safe_width // 5) + sequence[10 + tree_index] % 3
        if trunk_x >= safe_width - 1:
            continue
        lines[8][trunk_x] = "|"
        lines[7][max(0, trunk_x - 1)] = "/"
        lines[7][trunk_x] = "^"
        if trunk_x + 1 < safe_width:
            lines[7][trunk_x + 1] = "\\"

    ground = "_" * safe_width
    lines[10] = list(ground)
    return "\n".join("".join(row).rstrip() for row in lines)


def build_ascii_ocean_scene(text, width=48):
    safe_width = max(32, min(int(width or 48), 72))
    sequence = build_deterministic_sequence(text + "|ocean", 48, 7)
    lines = [" " * safe_width for _ in range(9)]
    mutable_lines = [list(line) for line in lines]

    moon_x = safe_width - 10 - sequence[0] % 8
    mutable_lines[1][moon_x] = "("
    if moon_x + 1 < safe_width:
        mutable_lines[1][moon_x + 1] = ")"

    boat_center = safe_width // 2 + sequence[1] % 5 - 2
    sail_top = max(2, boat_center - 1)
    if sail_top < safe_width:
        mutable_lines[2][sail_top] = "/"
        if sail_top + 1 < safe_width:
            mutable_lines[2][sail_top + 1] = "|"
        if sail_top + 2 < safe_width:
            mutable_lines[2][sail_top + 2] = "\\"
    for offset, char in enumerate("/___\\"):
        x_pos = max(0, boat_center - 2) + offset
        if x_pos < safe_width:
            mutable_lines[4][x_pos] = char

    wave_patterns = ["~  ~~   ~~~~  ~~   ~", "~~   ~~~~   ~~  ~~~~", "~~~~  ~~   ~~~   ~~ "]
    for row_index in range(5, 9):
        pattern = wave_patterns[(row_index + sequence[row_index]) % len(wave_patterns)]
        repeated = (pattern * ((safe_width // len(pattern)) + 2))[:safe_width]
        mutable_lines[row_index] = list(repeated)

    return "\n".join("".join(row).rstrip() for row in mutable_lines)


def build_ascii_space_scene(text, width=48):
    safe_width = max(32, min(int(width or 48), 72))
    sequence = build_deterministic_sequence(text + "|space", 96, safe_width)
    lines = [list(" " * safe_width) for _ in range(10)]

    for index in range(14):
        x_pos = sequence[index]
        y_pos = 1 + (sequence[index + 14] % 6)
        lines[y_pos][x_pos] = ".*+"[index % 3]

    planet_center = safe_width // 2 + sequence[30] % 7 - 3
    for offset, char in enumerate(" .-===-. "):
        x_pos = planet_center - 4 + offset
        if 0 <= x_pos < safe_width:
            lines[3][x_pos] = char
    for offset, char in enumerate("(  o o  )"):
        x_pos = planet_center - 4 + offset
        if 0 <= x_pos < safe_width:
            lines[4][x_pos] = char
    for offset, char in enumerate(" '-===-' "):
        x_pos = planet_center - 4 + offset
        if 0 <= x_pos < safe_width:
            lines[5][x_pos] = char

    ship_x = 4 + sequence[31] % max(6, safe_width // 3)
    for offset, char in enumerate("<===>"):
        x_pos = ship_x + offset
        if 0 <= x_pos < safe_width:
            lines[7][x_pos] = char

    return "\n".join("".join(row).rstrip() for row in lines)


def build_ascii_abstract_scene(text, width=48):
    safe_width = max(28, min(int(width or 48), 72))
    height = 11
    sequence = build_deterministic_sequence(text + "|abstract", 64, 9)
    center_x = safe_width // 2
    center_y = height // 2
    lines = []
    glyphs = [".", "*", "+", "o"]
    for row_index in range(height):
        row = []
        for col_index in range(safe_width):
            distance = abs(col_index - center_x) + abs(row_index - center_y)
            wave = (distance + sequence[(row_index + col_index) % len(sequence)]) % 7
            if wave == 0:
                row.append(glyphs[(row_index + col_index) % len(glyphs)])
            elif abs(col_index - center_x) == abs(row_index - center_y) and distance < min(center_x, center_y) + 1:
                row.append("/" if col_index <= center_x else "\\")
            elif (row_index + col_index + sequence[row_index % len(sequence)]) % 11 == 0:
                row.append("-")
            else:
                row.append(" ")
        lines.append("".join(row).rstrip())
    return "\n".join(lines)


def build_procedural_ascii_art(text, width=48, style="auto"):
    theme_name = infer_procedural_ascii_theme(text)
    builders = {
        "cityscape": build_ascii_cityscape,
        "landscape": build_ascii_landscape,
        "ocean": build_ascii_ocean_scene,
        "space": build_ascii_space_scene,
        "abstract": build_ascii_abstract_scene,
    }
    art_text = builders.get(theme_name, build_ascii_abstract_scene)(text, width=width)
    normalized_style = str(style or "auto").strip().lower() or "auto"
    if normalized_style == "boxed":
        return build_outer_box(art_text.splitlines(), title="ASCII ART")
    return art_text


def select_ascii_template(subject_name, style):
    variants = ASCII_ART_TEMPLATES.get(subject_name, {})
    normalized_style = str(style or "auto").strip().lower() or "auto"
    if normalized_style in variants:
        return variants[normalized_style]
    if normalized_style == "boxed":
        return variants.get("default", "")
    if normalized_style == "wide" and variants.get("wide"):
        return variants["wide"]
    if normalized_style == "cute" and variants.get("cute"):
        return variants["cute"]
    if normalized_style == "minimal" and variants.get("minimal"):
        return variants["minimal"]
    return variants.get("default", "")


def render_ascii_art(prompt, style="auto", width=48):
    normalized_prompt = normalize_ascii_art_prompt(prompt)
    normalized_style = str(style or "auto").strip().lower() or "auto"
    safe_width = max(24, min(int(width or 48), 72))
    render_mode = infer_ascii_art_mode(normalized_prompt, normalized_style)
    subject_name = infer_ascii_art_subject(normalized_prompt)

    if normalized_style == "wide":
        safe_width = min(72, safe_width + 12)

    if normalized_style == "banner":
        art_text = build_ascii_banner(normalized_prompt, width=safe_width)
    elif render_mode == "diagram":
        art_text = build_ascii_diagram(normalized_prompt, width=safe_width, boxed=normalized_style == "boxed")
    elif render_mode == "logo":
        art_text = build_terminal_logo(normalized_prompt, width=safe_width, boxed=True)
    else:
        art_text = select_ascii_template(subject_name, normalized_style)
        if not art_text:
            art_text = build_procedural_ascii_art(normalized_prompt, width=safe_width, style=normalized_style)
        elif normalized_style == "boxed":
            art_text = build_outer_box(art_text.splitlines(), title="ASCII ART")

    return "\n".join(
        [
            f"ASCII artwork for: {normalized_prompt}",
            art_text,
        ]
    )


__all__ = [
    "normalize_ascii_art_prompt",
    "infer_ascii_art_subject",
    "infer_ascii_art_mode",
    "build_outer_box",
    "build_ascii_banner",
    "build_terminal_logo",
    "extract_diagram_labels",
    "build_ascii_diagram",
    "infer_procedural_ascii_theme",
    "build_procedural_ascii_art",
    "select_ascii_template",
    "render_ascii_art",
]