#!/bin/bash
# kiln-ui gate: flags custom CSS, non-house controls, and text that breaks copy_style.md in web UI changes.
#
# Usage:
#   ui_gate.sh --range <git-range> [--repo <path>]   # added lines of a diff (the unit's landing check)
#   ui_gate.sh --files <file>...                       # whole .svelte and .ts files (calibration, audits, old text on a changed screen)
#   ui_gate.sh --worktree [--repo <path>]              # added lines of the uncommitted diff, plus untracked files
#
# Markup rules read .svelte files. Text rules also read .ts files, where cards, menus, and the
# sidebar keep their strings.
#
# Output: one line per hit  SEV<TAB>RULE<TAB>file:line<TAB>snippet, then a summary.
# SEV: FAIL = fix it. It stays only if it's a false hit, if a plan row names the prop that the control
#      lacks, if it was there before and the screen isn't new or redesigned (list it in the handback),
#      or if the owner decided it or still has to. Name it by file:line in the component plan.
#      WARN = fix it, or give the reason in the component plan. INFO = listed only.
# Exit 1 when any FAIL hit remains. Allowlist: ui_gate_allow.txt beside this script (one regex per
# line, matched against "file<TAB>snippet", optionally prefixed "RULE_NAME:" to scope it to that one
# rule), for house idioms that are not defects. Names the app has replaced: ui_gate_names.txt.
#
# Rules are calibrated on all of app/web_ui/src: the reference screens (run page, edit task,
# synthetic data) run at 0 FAIL.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ALLOW="$HERE/ui_gate_allow.txt"
NAMES="$HERE/ui_gate_names.txt"
REPO=.
MODE=""; RANGE=""; FILES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --range) MODE=range; RANGE=$2; shift 2
      case "$RANGE" in *..*) ;; *) echo "ui_gate: --range needs <base>..<tip>, got: $RANGE" >&2; exit 2;; esac;;
    --worktree) MODE=worktree; shift;;
    --files) MODE=files; shift; while [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; do FILES+=("$1"); shift; done;;
    --repo) REPO=$2; shift 2;;
    *) echo "unknown arg $1" >&2; exit 2;;
  esac
done
[ -z "$MODE" ] && { sed -n 2,22p "$0"; exit 2; }

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
LINES="$TMP/lines.tsv"   # file:line<TAB>content

# ---- collect the lines under review -------------------------------------------------------
reviewable() { grep -E '^app/web_ui/src/.*\.(svelte|ts)(:|$)' | grep -vE '\.test\.|/__tests__/|_mock|/dev/|/preview/|api_schema\.d\.ts'; }
# Untracked files are invisible to `git diff`, so a brand-new component would otherwise review as
# zero lines. Worktree mode scans each of them whole, the way --files does.
untracked_files() { git -C "$REPO" ls-files --others --exclude-standard -- 'app/web_ui/src'; }
case "$MODE" in
  files)
    for f in "${FILES[@]}"; do
      [ -f "$f" ] || { echo "ui_gate: no such file: $f" >&2; exit 2; }
      case "$f" in *.test.*|*/__tests__/*|*api_schema.d.ts) continue;; esac
      # A guide or a script carries <label> examples that are not screens.
      case "$f" in *.svelte|*.ts) ;; *) echo "skipped, not a .svelte or .ts file: $f" >&2; continue;; esac
      awk -v f="$f" '{ print f ":" NR "\t" $0 }' "$f"
    done > "$LINES" ;;
  range|worktree)
    if [ "$MODE" = range ]; then D=(git -C "$REPO" diff -U0 --no-color --no-ext-diff --src-prefix=a/ --dst-prefix=b/ "$RANGE")
    else D=(git -C "$REPO" diff -U0 --no-color --no-ext-diff --src-prefix=a/ --dst-prefix=b/ HEAD); fi
    "${D[@]}" -- 'app/web_ui/src' > "$TMP/diff.txt" || { echo "ui_gate: git diff failed, nothing was reviewed" >&2; exit 2; }
    awk '
      /^diff --git/ { file=$4; sub(/^b\//,"",file); next }
      /^@@/ { split($3,a,","); ln=substr(a[1],2)+0; next }
      /^\+\+\+/ { next }
      /^\+/ { print file ":" ln "\t" substr($0,2); ln++; next }
      /^-/ { next }
      { ln++ }' "$TMP/diff.txt" | reviewable > "$LINES"
    if [ "$MODE" = worktree ]; then
      untracked_files | reviewable \
        | while read -r f; do awk -v f="$f" '{ print f ":" NR "\t" $0 }' "$REPO/$f"; done >> "$LINES"
    fi
    # Files in the shared dirs (lib/ui, lib/components, the form controls, app_page, and the SDG kiln_pro_*
    # components the builder shares). One that the diff changes, moves, or deletes has other callers. A new
    # one has none yet, so it's only listed. An icon isn't a control.
    shared() {  # <sev> <rule> <what to do>, reads file names
      grep -E '^app/web_ui/src/(lib/ui/|lib/components/|lib/utils/form_|routes/\(app\)/app_page\.svelte|routes/\(app\)/generate/\[project_id\]/\[task_id\]/kiln_pro_)' \
        | grep -vE '\.test\.|/__tests__/' | awk -v s="$1" -v r="$2" -v t="$3" '{ print s "\t" r "\t" $0 ":0\t" t }'
    }
    { "${D[@]}" --name-only --diff-filter=a -- 'app/web_ui/src' \
        | shared WARN SHARED_CONTROL_TOUCHED "shared control edited: needs its own commit and a stated decision (section 4)"
      { "${D[@]}" --name-only --diff-filter=A -- 'app/web_ui/src'; [ "$MODE" = range ] || untracked_files; } \
        | grep -v '/icons/' | shared INFO NEW_SHARED_FILE "new shared file: say in the plan why no house control fits"
    } > "$TMP/shared.tsv" ;;
esac
[ -f "$TMP/shared.tsv" ] || : > "$TMP/shared.tsv"

# Comment text is not markup. Comment SPANS (<!-- -->, /* */, on one line or across several) are
# cut out of each reviewed line by scanning the whole file at the reviewed revision, so prose that
# mentions "btn-outline" is not a hit while markup before or after the comment on the same line
# still is. A // comment is cut to the end of its line (the // of a URL has no space before it), and a
# line that starts with -- is dropped.
CODE="$TMP/code.tsv"   # .svelte lines, for the markup rules
TEXT="$TMP/text.tsv"   # .svelte and .ts lines, for the text rules
AGENT="$TMP/agent.tsv" # the lines of agentInfo.set(...): the Assistant reads them, no screen shows them
code_spans() {  # <file> -> prints "file:line<TAB>agent or screen<TAB>the line without its comments"
  local f=$1 src
  case "$MODE" in
    range) src=$(git -C "$REPO" show "${RANGE##*..}:$f" 2>/dev/null) ;;
    *)     src=$(cat "$([ "$MODE" = files ] && echo "$f" || echo "$REPO/$f")" 2>/dev/null) ;;
  esac
  [ -z "$src" ] && return 0
  printf '%s\n' "$src" | awk -v f="$f" '
    { rest=$0; out=""
      while (1) {
        if (!inblk) { o1=index(rest,"<!--"); o2=match(rest,/(^|[[:space:];{(])\/\*/) ? RSTART+RLENGTH-2 : 0; o=(o1&&o2)?(o1<o2?o1:o2):(o1?o1:o2)
                      if (!o) { out=out rest; break }
                      inblk=(o==o1)?1:2; out=out substr(rest,1,o-1); rest=substr(rest,o+ (inblk==1?4:2)) }
        else { c=index(rest,(inblk==1)?"-->":"*/"); if (!c) { rest=""; break }
               rest=substr(rest,c+ ((inblk==1)?3:2)); inblk=0 }
      }
      sub(/[[:space:]]\/\/.*$/,"",out)
      line[NR]=out
    }
    # A long tag has its attributes on lines of their own. An input keeps its type on its first line
    # here, so that a checkbox does not read as a text field.
    END { for (i=1; i<=NR; i++) { o=line[i]
            if (o ~ /agentInfo\.set\(/) agent=1
            kind=agent?"agent":"screen"; if (o ~ /\}\)/) agent=0
            if (o ~ /<input[[:space:]]*$/) for (j=i+1; j<=NR; j++) {
              if (match(line[j], /type="[a-z]+"/)) { o=o " " substr(line[j],RSTART,RLENGTH); break }
              if (line[j] ~ /\/>/) break }
            print f ":" i "\t" kind "\t" o } }'
}
cut -d: -f1 "$LINES" | sort -u | while read -r f; do code_spans "$f"; done > "$TMP/spans.tsv"
# Replace each reviewed line with its comment-free text; a line that is all comment drops out.
: > "$AGENT"; : > "$TEXT"
awk -F'\t' -v agent="$AGENT" -v text="$TEXT" '
     NR==FNR { c=$0; sub(/^[^\t]*\t[^\t]*\t/,"",c); span[$1]=c; kind[$1]=$2; next }
     { c=$0; sub(/^[^\t]*\t/,"",c); if ($1 in span) c=span[$1]
       if (c ~ /^[[:space:]]*($|\/\/|\*|--)/) next
       print $1 "\t" c > (kind[$1]=="agent" ? agent : text) }' "$TMP/spans.tsv" "$LINES"
grep -E '^[^	]*\.svelte:[0-9]+	' "$TEXT" > "$CODE" || true

# ---- rules --------------------------------------------------------------------------------
# R <sev> <rule> <grep -E pattern> [exclude pattern] [also match] [also match]
# T: the same, for the text rules.
R() { rule_hits "$CODE" "$@"; }
T() { rule_hits "$TEXT" "$@"; }
rule_hits() {
  local src=$1; shift
  local sev=$1 rule=$2 pat=$3 excl=${4:-'^$'}
  grep -E "$pat" "$src" | grep -vE "$excl" | { if [ -n "${5:-}" ]; then grep -E "$5"; else cat; fi; } | { if [ -n "${6:-}" ]; then grep -E "$6"; else cat; fi; } | awk -v s="$sev" -v r="$rule" '{ print s "\t" r "\t" $0 }'
}
{
cat "$TMP/shared.tsv"
# 1. A form field built by hand instead of FormElement (checkbox/radio/file/hidden and the
#    drawer toggle are not form fields in the guide's sense).
R FAIL RAW_FORM_FIELD '<(textarea|input|select)\b' 'type="(checkbox|radio|file|hidden|search)"|drawer-toggle|class="(toggle|range|rating|checkbox)|rating-hidden|placeholder="Search'
# 2. A hand-written <label> (FormElement owns labels). Drawer labels and daisy label wrappers excluded.
R FAIL RAW_LABEL '<label\b' 'for="main-drawer"|drawer-|class="label\b|class="cursor-pointer label'
# 3. A hand-rolled expander (Collapse owns disclosure).
R FAIL HANDROLLED_EXPANDER 'aria-expanded=|rotate-180|expanded[[:space:]]*=[[:space:]]*!' 'lib/ui/collapse\.svelte|dropdown|menu'
# 4. Selection state painted with a status colour (the house selection style is
#    btn-outline -> btn-secondary when selected; see routes/(app)/run/rating.svelte).
R FAIL STATUS_COLOR_TOGGLE "\\?[[:space:]]*['\"]btn-(success|error|warning)['\"]|btn-(success|error|warning)['\"][[:space:]]*:[[:space:]]*['\"]btn-outline"
# 5. "View ..." as a button label, on a button, a link styled as one, or a label prop.
T FAIL VIEW_LABEL '\b(label|button_label|button_text|text|cta)[:=][[:space:]]*"View [A-Za-z]|>[[:space:]]*View ([A-Z]|in )|^[^	]+	[[:space:]]*View [A-Z][A-Za-z]*( [A-Za-z]+)*[[:space:]]*$' '<summary'
# 6. A self-styled rounded container (rounded + surface/border + padding on one element)
#    that is not the click card of card_style.md. Badges, marks, avatars, pills excluded.
R FAIL TINTED_BOX 'class="[^"]*\brounded(-(sm|md|lg|xl|2xl|3xl))?\b[^"]*"' 'hover:border-primary/50|card-bordered|badge|<mark|rounded-full|avatar|loading|tooltip|dropdown|menu|modal|toast|progress|kbd|<input|<textarea|<code|<pre|overflow-x-auto|rounded-box' '\b(bg-(base-[0-9]+|primary|warning|success|error|info|gray|red|yellow|green|blue)(/[0-9]+)?|border-(warning|success|error|info|primary)/[0-9]+)\b' '\bp[xy]?-[0-9]'
R WARN ROUNDED_FRAME 'class="[^"]*\brounded(-(sm|md|lg|xl|2xl|3xl))?\b[^"]*\bborder\b[^"]*"' 'hover:border-primary/50|card-bordered|badge|<mark|rounded-full|avatar|loading|tooltip|dropdown|menu|modal|toast|progress|kbd|<input|<textarea|<code|<pre|bg-|border-(warning|success|error|info|primary)/|rounded-lg border[" ]'
# 7. A prop that overrides a shared control's typography or size.
R FAIL CONTROL_TYPOGRAPHY_OVERRIDE '\b(text_size|filled_icon)=' 'text_size="(sm|base)"'
# 8. Shadow or border colour added by hand outside the click card of card_style.md.
R WARN CUSTOM_SURFACE '\bshadow(-(sm|md|lg|xl))?\b|\bborder-(gray|slate|zinc|neutral|primary|secondary|success|error|warning|base-[0-9]+)(/[0-9]+)?\b' 'hover:border-primary/50|card-bordered|dropdown|menu|tooltip|<mark'
# 8b. An outline other than the one of card_style.md: a card with a shadow at rest. Things that
#     float over the page keep theirs.
R FAIL OUTLINE_STYLE '\bcard-bordered\b|class="([^"]* )?border ([^"]* )?shadow(-(sm|md|lg|xl|2xl))?[" ]|class="([^"]* )?shadow(-(sm|md|lg|xl|2xl))? ([^"]* )?border[" ]' 'dropdown|menu|tooltip|modal|z-\[|\bfixed\b|\babsolute\b'
# 9. Ghost and outline buttons (house: standard grey btn; outline for special cases;
#    btn-outline btn-primary for pick-one-of-many).
R WARN GHOST_OR_OUTLINE_BUTTON '\bbtn-ghost\b|\bbtn-outline\b' 'btn-outline btn-primary|btn-primary btn-outline|btn-circle|btn-square'
# 10. Font weight outside the guide (bold only on page and part titles; semibold never).
R WARN FONT_WEIGHT '\bfont-(semibold|extrabold|black)\b|\bfont-bold\b' 'text-(xl|2xl|3xl) font-bold|font-bold text-(xl|2xl|3xl)'
# 10b. A heading built from classes instead of SettingsHeader, Intro, or AppPage. The controls in lib/ui
#      own their headings, and the setup flow (fullscreen) has its own. The part title of the design guide
#      (text-xl font-bold) is built by hand, so it's a hit only with another class for its text.
OWN_HEADINGS='/lib/ui/|/app_page\.svelte|/\(fullscreen\)/|\binput\b|\bbtn\b'
PART_TITLE='class="([^" ]+ )*(text-xl ([^" ]+ )*font-bold|font-bold ([^" ]+ )*text-xl)[ "]'
TEXT_CLASS='([a-z0-9]+:)?(text-(\[|xs|sm|base|lg|[2-9]xl|[a-z]+-[0-9]|primary|secondary|success|error|warning)|font-(light|normal|medium|semibold)|tracking-|leading-|uppercase|italic)|[a-z0-9]+:(text-xl|font-bold)'
R FAIL HAND_BUILT_HEADING 'class="[^"]*\btext-(lg|xl|2xl|3xl)\b[^"]*\bfont-(medium|semibold|bold)\b|class="[^"]*\bfont-(medium|semibold|bold)\b[^"]*\btext-(lg|xl|2xl|3xl)\b' "$OWN_HEADINGS|$PART_TITLE"
R FAIL HAND_BUILT_HEADING "$PART_TITLE" "$OWN_HEADINGS" "class=\"([^\" ]+ )*text-xl ([^\" ]+ )*($TEXT_CLASS)|class=\"([^\" ]+ )*($TEXT_CLASS)[^\" ]* ([^\" ]+ )*text-xl[ \"]"
# 10c. Part titles and section titles in one file. One hit per file, on the first of these titles in the
#      reviewed lines. A page that gets one of them from another component is for the review.
awk -F'\t' -v part="$PART_TITLE" '
     NR==FNR { f=$1; sub(/:[0-9]+$/,"",f); c=$0; sub(/^[^\t]*\t[^\t]*\t/,"",c)
               if (f != last) { list=0; last=f }
               if (c ~ /<PropertyList/) list=1
               if (c ~ part || (list && c ~ /[[:space:]]title=/)) { parts[f]=1; title[$1]=1 }
               if (list && c ~ /(^|[^=])>/) list=0
               if (c ~ /<(SettingsHeader|KilnSection|CarouselSection)([^A-Za-z]|$)/) { sections[f]=1; title[$1]=1 }
               next }
     { f=$1; sub(/:[0-9]+$/,"",f)
       if (parts[f] && sections[f] && ($1 in title) && !done[f]++) print "WARN\tMIXED_TITLES\t" $0 "   (part titles and section titles in one file)" }' "$TMP/spans.tsv" "$CODE"
# 11. Text colour outside the guide (text-gray-500 is the secondary colour).
R WARN NON_GUIDE_TEXT_COLOR '\btext-(gray|slate|zinc|neutral)-(300|400|600|700|800|900)\b' 'text-gray-400.*icon|<svg|placeholder'
# 12. Tinted backgrounds outside the palette section.
R WARN NON_GUIDE_BG '\bbg-(gray|slate|zinc|neutral|yellow|amber|red|green|blue)-[0-9]+\b|\bbg-(primary|secondary|success|error|warning|info)/[0-9]+\b' '<mark|MARK_CLASS'
# 13. Arbitrary values (house idioms allowlisted below).
R INFO ARBITRARY_VALUE '\[[0-9.]+(px|rem|vh|vw|%)\]|\[min\(|\[calc\(' 'max-w-\[(1400|900|300|340)px\]|min-h-\[50vh\]|max-h-\[(70|80)vh\]|min-h-\[calc\(100vh|w-\[70%\]|max-w-\[70%\]'

# Text rules (copy_style.md).
# 14. A subtitle, description, or tooltip that doesn't end with a period. A value that ends in a path,
#     a URL, or a quoted sentence is an example to copy. One that ends in {name}, or that has only
#     capitalized words, is a name.
R FAIL NO_END_PERIOD '\b(subtitle|description|info_description|tooltip_text)="[A-Z][^"]* [^"]*[^].?!:)"]"' '\b(subtitle|description|info_description|tooltip_text)="([^"]*(/[^ "]*|[.?!]'"'"'|\})|[A-Z0-9][^" ]*( [A-Z0-9][^" ]*)*)"'
# 15. A list of three or more without the serial comma.
T WARN SERIAL_COMMA '[A-Za-z0-9-], ([A-Za-z0-9/-]+ ){1,3}(and|or) [A-Za-z]' ', (like|such|with|including|covering|not|no|so|but|which|that|then|to|in|from|manually|and|or) '
# 16. Help text as long as a page of docs: three sentences, or 200 characters.
T WARN LONG_HELP_TEXT '\b(info_description|tooltip_text|tooltip)[:=][[:space:]]*"([^"]{200,}|[^"]*[.?!] [A-Z][^"]*[.?!] [A-Z][^"]*)"'
# 17. An em-dash in a sentence.
T WARN EM_DASH '[A-Za-z0-9.,)}>] — [A-Za-z${]'
# 18. A name that the app has replaced. In agentInfo it's a warning: the Assistant repeats the names that
#     it reads there, but no screen shows them.
if [ -f "$NAMES" ]; then
  while IFS='>' read -r old new; do
    { T FAIL RETIRED_NAME "$old" 'new Error\(|\bimport\b'; rule_hits "$AGENT" WARN RETIRED_NAME "$old"; } \
      | awk -v n="$new" '{ print $0 "   (use: " n ")" }'
  done < <(grep -vE '^[[:space:]]*(#|$)' "$NAMES" | sed -E 's/[[:space:]]*=>[[:space:]]*/>/')
fi
# An allow line prefixed "RULE_NAME:" only silences that rule; a bare line silences every rule.
} | { if [ -f "$ALLOW" ]; then grep -vE -f <(grep -vE '^\s*(#|$)' "$ALLOW" \
        | awk -v t="\t" '/^[A-Z_]+:/ { r=$0; sub(/:.*/,"",r); p=$0; sub(/^[A-Z_]+:/,"",p); print t r t ".*" p; next }
                          { print t "[A-Z_]+" t ".*" $0 }'); else cat; fi; } \
  | sort -t$'\t' -k1,1 -k2,2 -k3,3 | uniq > "$TMP/hits.tsv"

cat "$TMP/hits.tsv"
echo "=== kiln-ui gate: $(wc -l < "$LINES" | tr -d ' ') lines reviewed, $(wc -l < "$TMP/hits.tsv" | tr -d ' ') hits ==="
cut -f1,2 "$TMP/hits.tsv" | sort | uniq -c | sort -k2,2 -k1,1rn
NFAIL=$(grep -c '^FAIL' "$TMP/hits.tsv" || true)
if [ "${NFAIL:-0}" -gt 0 ]; then echo "RESULT: FAIL ($NFAIL FAIL hits: fix each. A spec or a comp is no reason to keep one, see kiln-ui section 3)"
elif [ ! -s "$LINES" ]; then echo "RESULT: NOTHING REVIEWED (check the range, and run from the repo root)"
else echo "RESULT: PASS (fix each WARN, or give its reason in the component plan)"; fi
[ "$MODE" = files ] || echo "NOT CHECKED HERE: what the text says, names, states, dead ends, wrapping, two outlines on a page. That is the fresh review (kiln-ui section 6)."
[ "${NFAIL:-0}" -eq 0 ]
