pragma Singleton
import QtQuick

// ============================================================
// Mono Editorial — design tokens (single source of truth)
// Scale-aware + theme-aware. The whole app re-skins by changing
// the four state keys below (driven by Controller via Main.qml).
// All historical token NAMES are preserved so existing QML keeps working.
// ============================================================
QtObject {
    id: theme

    // ---- user-driven appearance state (set from Main <- controller) ----
    property string mode: "noir"          // noir | graphite | midnight | day
    property string accentKey: "warm"     // warm | steel | celadon | clay | neutral
    property string typeKey: "modern"     // modern | editorial | mono
    property string densityKey: "normal"  // compact | normal | roomy
    property real scale: 1.0

    readonly property bool light: mode === "day"

    // ---- palette lookup (per mode) ----
    function _palette(m) {
        if (m === "day") return {
            bg:"#f9f9f7", codeBg:"#f6f6f4", panel:"#ffffff", panelDeep:"#fcfcfb",
            surface:Qt.rgba(0.10,0.09,0.07,0.045), surface2:Qt.rgba(0.10,0.09,0.07,0.09),
            border:Qt.rgba(0.10,0.09,0.07,0.14), borderSoft:Qt.rgba(0.10,0.09,0.07,0.08),
            text:"#1a1a19", textBright:"#000000", textDim:"#52514e", textMute:"#898781",
            ok:"#4f7337", okA:Qt.rgba(0.31,0.45,0.22,0.13), warn:"#9a5a2a", warnA:Qt.rgba(0.6,0.35,0.16,0.11), err:"#b93535",
            userFg:"#1c1910", userBorder:Qt.rgba(0,0,0,0.16),
            synCom:"#9c9483", synKw:"#5b4f37", synFn:"#7a6a3f", synAttr:"#8a583a", synNum:"#5f7a45", synStr:"#8a583a"
        }
        if (m === "graphite") return {
            bg:"#181817", codeBg:"#131313", panel:"#2c2c2a", panelDeep:"#1c1c1b",
            surface:Qt.rgba(1,1,1,0.055), surface2:Qt.rgba(1,1,1,0.095),
            border:Qt.rgba(1,1,1,0.12), borderSoft:Qt.rgba(1,1,1,0.075),
            text:"#e7e5df", textBright:"#f0efec", textDim:"#bebbb2", textMute:"#898781",
            ok:"#91d68b", okA:Qt.rgba(0.57,0.84,0.55,0.12), warn:"#fab219", warnA:Qt.rgba(0.98,0.7,0.1,0.10), err:"#e34948",
            userFg:"#fafafa", userBorder:Qt.rgba(1,1,1,0.18),
            synCom:"#5e5b54", synKw:"#e8e2d4", synFn:"#d97757", synAttr:"#f0ae94", synNum:"#91d68b", synStr:"#bc9b7a"
        }
        if (m === "midnight") return {
            bg:"#0b0f19", codeBg:"#0d1220", panel:"#1a2032", panelDeep:"#131722",
            surface:Qt.rgba(1,1,1,0.05), surface2:Qt.rgba(1,1,1,0.085),
            border:Qt.rgba(1,1,1,0.11), borderSoft:Qt.rgba(1,1,1,0.07),
            text:"#e3e5e8", textBright:"#f0efec", textDim:"#b8bcc6", textMute:"#878d99",
            ok:"#91d68b", okA:Qt.rgba(0.57,0.84,0.55,0.12), warn:"#fab219", warnA:Qt.rgba(0.98,0.7,0.1,0.10), err:"#e34948",
            userFg:"#fafafa", userBorder:Qt.rgba(1,1,1,0.18),
            synCom:"#5e5b54", synKw:"#e8e2d4", synFn:"#d97757", synAttr:"#f0ae94", synNum:"#91d68b", synStr:"#bc9b7a"
        }
        // noir (default) — Claude-Desktop warm dark palette (extracted from CDS tokens)
        return {
            bg:"#0b0b0b", codeBg:"#0d0d0d", panel:"#1a1a19", panelDeep:"#151515",
            surface:Qt.rgba(1,1,1,0.05), surface2:Qt.rgba(1,1,1,0.09),
            border:Qt.rgba(1,1,1,0.10), borderSoft:Qt.rgba(1,1,1,0.06),
            text:"#c3c2b7", textBright:"#f0efec", textDim:"#a5a49a", textMute:"#898781",
            ok:"#91d68b", okA:Qt.rgba(0.57,0.84,0.55,0.12), warn:"#fab219", warnA:Qt.rgba(0.98,0.7,0.1,0.10), err:"#e34948",
            userFg:"#f0efec", userBorder:Qt.rgba(1,1,1,0.18),
            synCom:"#5e5b54", synKw:"#e8e2d4", synFn:"#d97757", synAttr:"#f0ae94", synNum:"#91d68b", synStr:"#bc9b7a"
        }
    }
    readonly property var _pal: _palette(mode)

    // ---- palette ----
    readonly property color bg:         _pal.bg
    readonly property color codeBg:     _pal.codeBg
    readonly property color panel:      _pal.panel
    readonly property color panelDeep:  _pal.panelDeep
    readonly property color surface:    _pal.surface
    readonly property color surface2:   _pal.surface2
    readonly property color border:     _pal.border
    readonly property color borderSoft: _pal.borderSoft

    readonly property color text:       _pal.text
    readonly property color textBright: _pal.textBright
    readonly property color textDim:    _pal.textDim
    readonly property color textMute:   _pal.textMute

    // ---- accent (Claude CDS light/dark calibrated hues) ----
    function _hue(k) {
        if (k === "steel")   return light ? "#256abf" : "#3987e5"   // Claude blue-500 / blue-400
        if (k === "celadon") return light ? "#008300" : "#55bf50"   // Claude green-500 / green-300
        if (k === "clay")    return light ? "#ba5b3c" : "#f09978"   // Claude clay-emphasized / orange-250
        if (k === "neutral") return light ? "#52514e" : "#a5a49a"   // Claude gray-600 / gray-300
        return light ? "#c6613f" : "#d97757" // warm/default — Claude brand terracotta
    }
    readonly property color accentHue: _hue(accentKey)
    readonly property color accent:     accentHue
    readonly property color accentSoft: Qt.rgba(accent.r, accent.g, accent.b, light ? 0.13 : 0.10)
    readonly property color accentLine: Qt.rgba(accent.r, accent.g, accent.b, light ? 0.42 : 0.30)

    // ---- Meshy brand (green) — for Meshy-related UI only ----
    readonly property color meshy:      "#c5f955"
    readonly property color meshyHover: "#a8e328"
    readonly property color meshyInk:   "#0e0e0e"
    readonly property color meshySoft:  Qt.rgba(0.773, 0.976, 0.333, 0.12)
    readonly property color meshyLine:  Qt.rgba(0.773, 0.976, 0.333, 0.38)

    readonly property color ok:         _pal.ok
    readonly property color okSoft:     _pal.okA
    readonly property color warn:       _pal.warn
    readonly property color warnSoft:   _pal.warnA
    readonly property color err:        _pal.err
    readonly property color info:       light ? "#3987e5" : "#5598e7"   // Claude blue (context gauge / toggles)

    readonly property color userFg:     _pal.userFg
    readonly property color userBorder: _pal.userBorder

    // ---- syntax highlight ----
    readonly property color synCom:  _pal.synCom
    readonly property color synKw:   _pal.synKw
    readonly property color synFn:   _pal.synFn
    readonly property color synAttr: _pal.synAttr
    readonly property color synNum:  _pal.synNum
    readonly property color synStr:  _pal.synStr

    // ---- shape (Claude-Desktop soft rounded cards & pills) ----
    readonly property int radSm: 8
    readonly property int radMd: 12
    readonly property int radLg: 14   // Claude --cds-radius-composer = .875rem

    // ---- typography (Claude Desktop: system sans = Segoe UI on Windows,
    // CJK falls through to Microsoft YaHei UI; mono = Cascadia/Consolas chain) ----
    function _fam(role) {
        if (typeKey === "mono") return "Cascadia Mono, Consolas, Microsoft YaHei UI"
        if (role === "mono") return "Cascadia Mono, Consolas, Microsoft YaHei UI"
        if (typeKey === "editorial") return "Georgia, Microsoft YaHei UI"
        // modern (default) — Claude --cds-font-system: ui-sans-serif/system-ui = Segoe UI on Windows,
        // with PingFang SC substituted by Microsoft YaHei UI for CJK glyphs.
        return "Segoe UI, Microsoft YaHei UI"
    }
    readonly property string fontDisplay: _fam("display")
    readonly property string fontBody:    _fam("body")
    readonly property string fontMono:    _fam("mono")

    function fs(px) { return Math.round(px * scale) }

    // Claude Desktop sizes: body 14px, prose 15px, caption 12px, code 13px
    readonly property int fMicro: fs(11)
    readonly property int fXs:    fs(12)
    readonly property int fSm:    fs(13)
    readonly property int fBody:  fs(14)
    readonly property int fMd:    fs(14)
    readonly property int fLg:    fs(16)
    readonly property int fXl:    fs(18)

    // editorial micro-label tracking
    readonly property real trackLabel: 1.6

    // ---- density (spacing only; does not touch font size) ----
    readonly property real density: densityKey === "compact" ? 0.82
                                   : densityKey === "roomy"   ? 1.22 : 1.0
    function sp(px) { return Math.round(px * scale * density) }
    readonly property int gap:   sp(14)   // between chat messages
    readonly property int gapLg: sp(20)
    readonly property int pad:   sp(14)   // pane padding
}
