#!/bin/bash
# Award Tracker - Local macOS Deploy Script
# Builds the native macOS .app bundle and installs it to /Applications
# (or a custom directory) so changes can be tested locally.
#
# Usage:
#   ./scripts/deploy-macos.sh
#   ./scripts/deploy-macos.sh --auto-kill
#   ./scripts/deploy-macos.sh --auto-kill --launch
#   ./scripts/deploy-macos.sh --skip-build --install-dir ~/Applications

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

AUTO_KILL=0
SKIP_BUILD=0
LAUNCH=0
INSTALL_DIR="/Applications"
SOURCE_APP="$REPO_ROOT/dist/AwardTracker.app"

usage() {
    cat <<'EOF'
Usage: ./scripts/deploy-macos.sh [options]

Options:
  --auto-kill           Stop any running AwardTracker process before deploying
  --skip-build          Deploy existing dist/AwardTracker.app without rebuilding
  --launch              Launch the deployed AwardTracker.app after installing
  --install-dir <path>  Target directory (default: /Applications)
  --source-app <path>   Path to built AwardTracker.app (default: dist/AwardTracker.app)
  -h, --help            Show this help message
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --auto-kill)
            AUTO_KILL=1
            shift
            ;;
        --skip-build)
            SKIP_BUILD=1
            shift
            ;;
        --launch)
            LAUNCH=1
            shift
            ;;
        --install-dir)
            if [ $# -lt 2 ]; then
                echo -e "${RED}Error: --install-dir requires a path argument.${NC}" >&2
                exit 1
            fi
            INSTALL_DIR="$2"
            shift 2
            ;;
        --source-app)
            if [ $# -lt 2 ]; then
                echo -e "${RED}Error: --source-app requires a path argument.${NC}" >&2
                exit 1
            fi
            SOURCE_APP="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo -e "${RED}Error: Unknown option '$1'.${NC}" >&2
            usage >&2
            exit 1
            ;;
    esac
done

find_running_pids() {
    pgrep -f "AwardTracker\.app/Contents/MacOS/awardtracker" 2>/dev/null || \
        pgrep -x "awardtracker" 2>/dev/null || true
}

stop_running_app() {
    local pids
    pids="$(find_running_pids)"
    if [ -z "$pids" ]; then
        return 0
    fi

    echo -e "${YELLOW}Running Award Tracker process(es) detected (PIDs: $(echo "$pids" | tr '\n' ' ')).${NC}"
    if [ "$AUTO_KILL" -ne 1 ]; then
        echo -e "${RED}Error: Award Tracker is currently running. Quit it from the menu bar or re-run with --auto-kill.${NC}" >&2
        exit 1
    fi

    echo -e "${YELLOW}Stopping running Award Tracker process(es) (--auto-kill)...${NC}"
    if command -v osascript >/dev/null 2>&1; then
        osascript -e 'tell application "AwardTracker" to quit' >/dev/null 2>&1 || true
    fi

    local i
    for i in 1 2 3 4 5 6; do
        if [ -z "$(find_running_pids)" ]; then
            echo -e "${GREEN}Stopped Award Tracker gracefully.${NC}"
            return 0
        fi
        sleep 0.5
    done

    pids="$(find_running_pids)"
    if [ -n "$pids" ]; then
        # shellcheck disable=SC2086
        kill -TERM $pids 2>/dev/null || true
        sleep 1
    fi

    pids="$(find_running_pids)"
    if [ -n "$pids" ]; then
        # shellcheck disable=SC2086
        kill -KILL $pids 2>/dev/null || true
        sleep 0.5
    fi

    if [ -n "$(find_running_pids)" ]; then
        echo -e "${RED}Error: Could not stop all running Award Tracker processes.${NC}" >&2
        exit 1
    fi
    echo -e "${GREEN}Stopped running Award Tracker process(es).${NC}"
}

TARGET_APP="$INSTALL_DIR/AwardTracker.app"

echo -e "${CYAN}==================================================${NC}"
echo -e "${CYAN}      Award Tracker Local Deploy (macOS)          ${NC}"
echo -e "${CYAN}==================================================${NC}"
echo -e "Target App        : ${TARGET_APP}"
echo -e "Auto-Kill Running : $([ "$AUTO_KILL" -eq 1 ] && echo "yes" || echo "no")"

# 1. Check / stop any running process before building or copying.
stop_running_app

# 2. Build the native .app bundle unless --skip-build was requested.
if [ "$SKIP_BUILD" -ne 1 ]; then
    echo -e "\n${YELLOW}Building macOS app bundle...${NC}"
    bash "$REPO_ROOT/scripts/build-macos.sh"
fi

if [ ! -d "$SOURCE_APP" ]; then
    echo -e "${RED}Error: App bundle not found at '$SOURCE_APP'. Run without --skip-build to build it first.${NC}" >&2
    exit 1
fi

# 3. Verify write permission to target install directory.
if [ ! -d "$INSTALL_DIR" ]; then
    if ! mkdir -p "$INSTALL_DIR" 2>/dev/null; then
        echo -e "${RED}Error: Cannot create '$INSTALL_DIR'. Re-run with sudo or use --install-dir ~/Applications.${NC}" >&2
        exit 1
    fi
fi

if [ ! -w "$INSTALL_DIR" ]; then
    echo -e "${RED}Error: Write permission denied for '$INSTALL_DIR'. Re-run with sudo or use --install-dir ~/Applications.${NC}" >&2
    exit 1
fi

# 4. Replace existing app bundle cleanly.
echo -e "\n${YELLOW}Deploying '$SOURCE_APP' -> '$TARGET_APP'...${NC}"
rm -rf "$TARGET_APP"
if command -v ditto >/dev/null 2>&1; then
    ditto "$SOURCE_APP" "$TARGET_APP"
else
    cp -R "$SOURCE_APP" "$TARGET_APP"
fi

# Strip quarantine attributes if present so local dev builds launch cleanly.
if command -v xattr >/dev/null 2>&1; then
    xattr -dr com.apple.quarantine "$TARGET_APP" 2>/dev/null || true
fi

# 5. Verify deployed executable matches the built bundle when present.
SRC_BIN="$SOURCE_APP/Contents/MacOS/awardtracker"
DST_BIN="$TARGET_APP/Contents/MacOS/awardtracker"
if [ -f "$SRC_BIN" ]; then
    if [ ! -f "$DST_BIN" ]; then
        echo -e "${RED}Error: Deployed binary missing at '$DST_BIN'.${NC}" >&2
        exit 1
    fi
    if command -v shasum >/dev/null 2>&1; then
        SRC_HASH="$(shasum -a 256 "$SRC_BIN" | awk '{print $1}')"
        DST_HASH="$(shasum -a 256 "$DST_BIN" | awk '{print $1}')"
        if [ "$SRC_HASH" != "$DST_HASH" ]; then
            echo -e "${RED}Error: SHA256 mismatch after deploy ($DST_HASH != $SRC_HASH).${NC}" >&2
            exit 1
        fi
    fi
fi

echo -e "\n${GREEN}==================================================${NC}"
echo -e "${GREEN}        LOCAL DEPLOY COMPLETED SUCCESSFULLY!      ${NC}"
echo -e "${GREEN}==================================================${NC}"
echo -e "Installed: ${TARGET_APP}"

if [ "$LAUNCH" -eq 1 ]; then
    echo -e "${CYAN}Launching Award Tracker...${NC}"
    if command -v open >/dev/null 2>&1; then
        open "$TARGET_APP"
    fi
fi
