/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Screen themes. All designs are original. */
#include "f98_theme.h"

#include "f98_gfx.h"

#define C(hex) F98_RGB(((hex) >> 16) & 255, ((hex) >> 8) & 255, (hex) & 255)

/* Piece colours in the order I O T S Z J L. */
static const uint16_t bright[7] = {C(0x35D0E8), C(0xF5C83A), C(0xB46CF0), C(0x4FD070),
                                   C(0xF0525A), C(0x4C82F5), C(0xF59540)};
static const uint16_t inks[7] = {C(0x0E8FA8), C(0xC98A00), C(0x8640B8), C(0x2C8C48),
                                 C(0xC8323C), C(0x2C58C0), C(0xD06818)};
static const uint16_t greens[7] = {C(0x9CFFB4), C(0x58F07C), C(0x3CD060), C(0x7CF898),
                                   C(0x2CB04C), C(0x48E070), C(0x34C058)};
static const uint16_t neon[7] = {C(0x2CF0FF), C(0xFFE04A), C(0xE050FF), C(0x40FFB0),
                                 C(0xFF3C80), C(0x6878FF), C(0xFF9050)};
static const uint16_t ambers[7] = {C(0x2A1500), C(0x3A1E00), C(0x4A2800), C(0x331A00),
                                   C(0x502C00), C(0x2E1800), C(0x442400)};
static const uint16_t olives[7] = {C(0x24301C), C(0x4E6238), C(0x24301C), C(0x4E6238),
                                   C(0x384A2A), C(0x384A2A), C(0x4E6238)};
static const uint16_t pures[7] = {C(0x00FFFF), C(0xFFFF00), C(0xFF60FF), C(0x00FF00),
                                  C(0xFF5050), C(0x80A0FF), C(0xFFA000)};
static const uint16_t candy[7] = {C(0x58B8CC), C(0xE0A83C), C(0xA880D0), C(0x68B078),
                                  C(0xE07888), C(0x7090D8), C(0xE09060)};
static const uint16_t chalks[7] = {C(0xD8F0FF), C(0xFFE8A0), C(0xE0C8FF), C(0xB8F0C8),
                                   C(0xFFB8B8), C(0xA8C8FF), C(0xFFD0A0)};
static const uint16_t embers[7] = {C(0xFFD890), C(0xFFB040), C(0xF07840), C(0xE8C070),
                                   C(0xE04838), C(0xC87860), C(0xFF9058)};
static const uint16_t plasmas[7] = {C(0x38D8F8), C(0xF8B830), C(0x9C70F0), C(0x68E048),
                                    C(0xFF58B0), C(0x3C78F0), C(0xF06028)};
static const uint16_t posts[7] = {C(0x2A8C94), C(0xC08A10), C(0x8A4CA4), C(0x6A8A1C),
                                  C(0xB02020), C(0x3A48A0), C(0xD8702C)};
static const uint16_t isotopes[7] = {C(0x48D8E8), C(0xF8E850), C(0xB878F0), C(0x50D818),
                                     C(0xF04C40), C(0x4C80F0), C(0xF89038)};
static const uint16_t balloons[7] = {C(0x20B4E0), C(0xE4AC00), C(0xA050C8), C(0x48A830),
                                     C(0xE04048), C(0x2C58C0), C(0xF07818)};
static const uint16_t tiles[7] = {C(0x10A0C0), C(0xD8A000), C(0x9048C0), C(0x38A048),
                                  C(0xD83438), C(0x3058C8), C(0xF07018)};
static const uint16_t glasses[7] = {C(0x58E0F0), C(0xF4DC70), C(0xB478FF), C(0x58D888),
                                    C(0xF86478), C(0x4C80FF), C(0xF8A050)};

const f98_theme_t f98_themes[] = {
    {
        .name = "Carbon", /* clean dark */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD,
        .background = F98_BG_PLAIN, .frame = F98_FRAME_FLAT, .select = F98_SEL_BAR,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x14171C), .bg_bottom = C(0x0A0C0F), .pattern = 0,
        .panel = C(0x20252D), .border = C(0x3A424E),
        .text = C(0xF0F3F7), .dim = C(0x8D98A8), .accent = C(0x3FC1F0), .accent2 = C(0x8A7BF5),
        .sel_bg = C(0x2A323D), .sel_text = C(0xFFFFFF),
        .good = C(0x4FD07A), .warn = C(0xF2B63C), .bad = C(0xF0606A),
        .clock_top = C(0xFFFFFF), .clock_bottom = C(0xC2CCDA), .clock_ghost = 0,
        .pieces = bright,
    },
    {
        .name = "Paper", /* light */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD,
        .background = F98_BG_DOTS, .frame = F98_FRAME_ROUND, .select = F98_SEL_FILL,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_FLAT,
        .bg_top = C(0xF6F3EC), .bg_bottom = C(0xECE7DC), .pattern = C(0xD6CFC0),
        .panel = C(0xFFFFFF), .border = C(0xC4BBA8),
        .text = C(0x24282E), .dim = C(0x6C6A64), .accent = C(0xD04A28), .accent2 = C(0x2C6C9C),
        .sel_bg = C(0x24282E), .sel_text = C(0xFFFFFF),
        .good = C(0x2C8C48), .warn = C(0xB87400), .bad = C(0xC8323C),
        .clock_top = C(0x24282E), .clock_bottom = C(0x24282E), .clock_ghost = 0,
        .pieces = inks,
    },
    {
        .name = "Phosphor", /* green terminal */
        .font = F98_FACE_SANS | F98_FONT_MONO | F98_FONT_PIXEL,
        .title_font = F98_FACE_SANS | F98_FONT_MONO | F98_FONT_CAPS | F98_FONT_PIXEL,
        .background = F98_BG_SCANLINES, .frame = F98_FRAME_BRACKET, .select = F98_SEL_CARET,
        .clock = F98_CLOCK_MATRIX, .cell = F98_CELL_HOLLOW,
        .bg_top = C(0x03140A), .bg_bottom = C(0x020A05), .pattern = C(0x000000),
        .panel = C(0x04200F), .border = C(0x1F8040),
        .text = C(0x5CF884), .dim = C(0x2CA050), .accent = C(0xB4FFC8), .accent2 = C(0x5CF884),
        .sel_bg = C(0x48E070), .sel_text = C(0x02100A),
        .good = C(0x5CF884), .warn = C(0xC8F060), .bad = C(0xF0F0A0),
        .clock_top = C(0x7CFF9C), .clock_bottom = C(0x7CFF9C), .clock_ghost = C(0x083018),
        .pieces = greens,
    },
    {
        .name = "Neon Dusk", /* synthwave */
        .font = F98_FACE_SANS | F98_FONT_BOLD,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_SLANT,
        .background = F98_BG_HORIZON, .frame = F98_FRAME_DOUBLE, .select = F98_SEL_OUTLINE,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_HOLLOW,
        .bg_top = C(0x12062E), .bg_bottom = C(0x4A0C58), .pattern = C(0x76268A),
        .panel = C(0x1C0A3C), .border = C(0xD83CC0),
        .text = C(0xFBE8FF), .dim = C(0xC090DC), .accent = C(0x34ECF8), .accent2 = C(0xFF4FA8),
        .sel_bg = C(0x3C1070), .sel_text = C(0xFFFFFF),
        .good = C(0x40FFB0), .warn = C(0xFFD050), .bad = C(0xFF5080),
        .clock_top = C(0xFFE070), .clock_bottom = C(0xFF4FA8), .clock_ghost = 0,
        .pieces = neon,
    },
    {
        .name = "Amber", /* amber LCD */
        .font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_PIXEL,
        .title_font = F98_FACE_ARCADE,
        .background = F98_BG_LCD, .frame = F98_FRAME_FLAT, .select = F98_SEL_FILL,
        .clock = F98_CLOCK_SEGMENT, .cell = F98_CELL_FLAT,
        .bg_top = C(0xFFA81C), .bg_bottom = C(0xF59208), .pattern = C(0xF09A14),
        .panel = C(0xFFB638), .border = C(0x6A3A00),
        .text = C(0x2A1500), .dim = C(0x744000), .accent = C(0x2A1500), .accent2 = C(0x5A3000),
        .sel_bg = C(0x2A1500), .sel_text = C(0xFFB638),
        .good = C(0x2A1500), .warn = C(0x5A3000), .bad = C(0x2A1500),
        .clock_top = C(0x2A1500), .clock_bottom = C(0x2A1500), .clock_ghost = C(0xE88C10),
        .pieces = ambers,
    },
    {
        .name = "Pocket", /* pixel handheld, four shades */
        .font = F98_FACE_SANS | F98_FONT_CAPS | F98_FONT_PIXEL,
        .title_font = F98_FACE_ARCADE,
        .background = F98_BG_CHECKER, .frame = F98_FRAME_NOTCH, .select = F98_SEL_FILL,
        .clock = F98_CLOCK_PIXEL, .cell = F98_CELL_DOT,
        .bg_top = C(0xC8D098), .bg_bottom = C(0xC8D098), .pattern = C(0xB4BF84),
        .panel = C(0xD8E0A8), .border = C(0x24301C),
        .text = C(0x24301C), .dim = C(0x4E6238), .accent = C(0x24301C), .accent2 = C(0x4E6238),
        .sel_bg = C(0x24301C), .sel_text = C(0xD8E0A8),
        .good = C(0x24301C), .warn = C(0x384A2A), .bad = C(0x24301C),
        .clock_top = C(0x24301C), .clock_bottom = C(0x24301C), .clock_ghost = 0,
        .pieces = olives,
    },
    {
        .name = "Contrast", /* high contrast */
        .font = F98_FACE_SANS | F98_FONT_BOLD,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_CAPS,
        .background = F98_BG_PLAIN, .frame = F98_FRAME_THICK, .select = F98_SEL_FILL,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_FLAT,
        .bg_top = 0x0000, .bg_bottom = 0x0000, .pattern = 0,
        .panel = 0x0000, .border = 0xFFFF,
        .text = 0xFFFF, .dim = C(0xD0D0D0), .accent = C(0xFFFF00), .accent2 = C(0x00FFFF),
        .sel_bg = C(0xFFFF00), .sel_text = 0x0000,
        .good = C(0x00FF00), .warn = C(0xFFFF00), .bad = C(0xFF6060),
        .clock_top = 0xFFFF, .clock_bottom = 0xFFFF, .clock_ghost = 0,
        .pieces = pures,
    },
    {
        .name = "Sorbet", /* pastel */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD,
        .background = F98_BG_STRIPES, .frame = F98_FRAME_ROUND, .select = F98_SEL_PILL,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_BEVEL,
        .bg_top = C(0xFFE2EA), .bg_bottom = C(0xDDE8FF), .pattern = C(0xFFF4F2),
        .panel = C(0xFFFFFF), .border = C(0xE0A8C4),
        .text = C(0x4A3A5C), .dim = C(0x7C6A90), .accent = C(0xB8407C), .accent2 = C(0x4878B8),
        .sel_bg = C(0x7A5AA8), .sel_text = C(0xFFFFFF),
        .good = C(0x3C8C60), .warn = C(0xB07020), .bad = C(0xC83C60),
        .clock_top = C(0xC04C88), .clock_bottom = C(0x6858B0), .clock_ghost = 0,
        .pieces = candy,
    },
    {
        .name = "Blueprint", /* technical drawing */
        .font = F98_FACE_SANS | F98_FONT_MONO,
        .title_font = F98_FACE_SANS | F98_FONT_MONO | F98_FONT_CAPS,
        .background = F98_BG_GRID, .frame = F98_FRAME_TICKS, .select = F98_SEL_OUTLINE,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_HOLLOW,
        .bg_top = C(0x12407C), .bg_bottom = C(0x0E3468), .pattern = C(0x20508C),
        .panel = C(0x0E3468), .border = C(0xA8CCF0),
        .text = C(0xF0F8FF), .dim = C(0xA8C8E8), .accent = C(0xFFE07C), .accent2 = C(0x8CE0FF),
        .sel_bg = C(0x1C5498), .sel_text = C(0xFFFFFF),
        .good = C(0xA0F0B8), .warn = C(0xFFE07C), .bad = C(0xFFA8A0),
        .clock_top = C(0xFFFFFF), .clock_bottom = C(0xFFFFFF), .clock_ghost = 0,
        .pieces = chalks,
    },
    {
        .name = "Orbit", /* night sky */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_CAPS,
        .background = F98_BG_STARS, .frame = F98_FRAME_ROUND, .select = F98_SEL_PILL,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x050818), .bg_bottom = C(0x1C2A58), .pattern = C(0xC8D4FF),
        .panel = C(0x182246), .border = C(0x3C4E88),
        .text = C(0xEEF2FF), .dim = C(0x98A8D8), .accent = C(0xFFC46C), .accent2 = C(0x7CB4FF),
        .sel_bg = C(0xFFC46C), .sel_text = C(0x141C38),
        .good = C(0x70E0A0), .warn = C(0xFFC46C), .bad = C(0xFF7C80),
        .clock_top = C(0xFFFFFF), .clock_bottom = C(0xA8C0FF), .clock_ghost = 0,
        .pieces = bright,
    },
    {
        .name = "Ember", /* warm dark */
        .font = F98_FACE_SANS | F98_FONT_SLANT,
        .title_font = F98_FACE_ARCADE,
        .background = F98_BG_HATCH, .frame = F98_FRAME_THICK, .select = F98_SEL_BAR,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x1C0E0A), .bg_bottom = C(0x3C140A), .pattern = C(0x2C140C),
        .panel = C(0x2A1610), .border = C(0x9C4020),
        .text = C(0xFFECD8), .dim = C(0xC89878), .accent = C(0xFF8C38), .accent2 = C(0xFFC860),
        .sel_bg = C(0x64240E), .sel_text = C(0xFFFFFF),
        .good = C(0xB8D860), .warn = C(0xFFC860), .bad = C(0xFF6048),
        .clock_top = C(0xFFD880), .clock_bottom = C(0xFF6028), .clock_ghost = 0,
        .pieces = embers,
    },
    {
        .name = "Ringworld", /* helmet display under a ring in the sky */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_CAPS | F98_FONT_SLANT,
        .background = F98_BG_RING, .frame = F98_FRAME_VISOR, .select = F98_SEL_PLATE,
        .clock = F98_CLOCK_SEGMENT, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x02050C), .bg_bottom = C(0x061826), .pattern = C(0xB8E4FF),
        .panel = C(0x06141E), .border = C(0x3C90B0),
        .text = C(0xDCF6FF), .dim = C(0x88BCD0), .accent = C(0x50D4FF), .accent2 = C(0xFFB440),
        .sel_bg = C(0x3C4A20), .sel_text = C(0xFFE0A0),
        .good = C(0x50D4FF), .warn = C(0xFFB440), .bad = C(0xFF5848),
        .clock_top = C(0x8CE8FF), .clock_bottom = C(0x8CE8FF), .clock_ghost = C(0x0A2230),
        .pieces = plasmas,
    },
    {
        .name = "Imageboard", /* a thread on an old message board */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD,
        .background = F98_BG_FADE, .frame = F98_FRAME_REPLY, .select = F98_SEL_REPLY,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_REPLY,
        .bg_top = C(0xFDD3A8), .bg_bottom = C(0xFFFDEC), .pattern = 0,
        .panel = C(0xF0E0C8), .border = C(0xD0B090),
        .text = C(0x740C08), .dim = C(0x8A6A5C), .accent = C(0x8C1008), .accent2 = C(0x38389C),
        .sel_bg = C(0xF0C4B0), .sel_text = C(0x740C08),
        .good = C(0x406010), .warn = C(0xA85C00), .bad = C(0xC01818),
        .clock_top = C(0x740C08), .clock_bottom = C(0x740C08), .clock_ghost = 0,
        .pieces = posts,
    },
    {
        .name = "Blades", /* glossy white between coloured blades */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD,
        .background = F98_BG_BLADES, .frame = F98_FRAME_GLOSS, .select = F98_SEL_GLOSS,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_BEVEL,
        .bg_top = C(0xFFFFFF), .bg_bottom = C(0xECEEF0), .pattern = C(0xE6EBF0),
        .panel = C(0xF6F8FA), .border = C(0x9CA8B4),
        .text = C(0x1C2228), .dim = C(0x48525C), .accent = C(0x285C08), .accent2 = C(0x9C4000),
        .sel_bg = C(0x387C10), .sel_text = C(0xFFFFFF),
        .good = C(0x4C9810), .warn = C(0xC87800), .bad = C(0xC82C2C),
        .clock_top = C(0x4C5864), .clock_bottom = C(0x1C2228), .clock_ghost = 0,
        .pieces = inks,
    },
    {
        .name = "Reactor", /* a glowing core in an organic machine */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_CAPS,
        .background = F98_BG_CORE, .frame = F98_FRAME_CAPSULE, .select = F98_SEL_GLOW,
        .clock = F98_CLOCK_BOLD, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x000400), .bg_bottom = C(0x000C00), .pattern = C(0x205808),
        .panel = C(0x000800), .border = C(0x408810),
        .text = C(0xE0FFC8), .dim = C(0x90C070), .accent = C(0xA0F020), .accent2 = C(0xF0F088),
        .sel_bg = C(0x90E010), .sel_text = C(0x001000),
        .good = C(0xA0F020), .warn = C(0xF8D040), .bad = C(0xFF7050),
        .clock_top = C(0xF0FFD8), .clock_bottom = C(0xB0F860), .clock_ghost = 0,
        .pieces = isotopes,
    },
    {
        .name = "Channels", /* calm white tiles over a curved shelf */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS,
        .background = F98_BG_SHELF, .frame = F98_FRAME_TILE, .select = F98_SEL_HALO,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_SOFT,
        .bg_top = C(0xFFFFFF), .bg_bottom = C(0xF0F4F4), .pattern = C(0xE4E8EC),
        .panel = C(0xFFFFFF), .border = C(0xB0BCC4),
        .text = C(0x3C4854), .dim = C(0x647280), .accent = C(0x0880B0), .accent2 = C(0xD06810),
        .sel_bg = C(0xD4F0FC), .sel_text = C(0x085880),
        .good = C(0x18A0D0), .warn = C(0xE08800), .bad = C(0xD83838),
        .clock_top = C(0x6C849C), .clock_bottom = C(0x546C84), .clock_ghost = 0,
        .pieces = balloons,
    },
    {
        .name = "Dual", /* flat panes on squared paper: a dial and a calendar */
        .font = F98_FACE_SANS | F98_FONT_PIXEL,
        .title_font = F98_FACE_SANS | F98_FONT_BOLD | F98_FONT_PIXEL,
        .background = F98_BG_GRAPH, .frame = F98_FRAME_PANE, .select = F98_SEL_MARKS,
        .clock = F98_CLOCK_PIXEL, .cell = F98_CELL_TILE,
        .bg_top = C(0xF4F6F8), .bg_bottom = C(0xE4E8EC), .pattern = C(0xD0D8E0),
        .panel = C(0xFFFFFF), .border = C(0x7C8894),
        .text = C(0x20282F), .dim = C(0x586470), .accent = C(0x38689C), .accent2 = C(0xB84C10),
        .sel_bg = C(0xD8E8F8), .sel_text = C(0x14304C),
        .good = C(0x2C8C48), .warn = C(0xB87400), .bad = C(0xC8323C),
        .clock_top = C(0x303C48), .clock_bottom = C(0x303C48), .clock_ghost = 0,
        .pieces = tiles,
    },
    {
        .name = "Towers", /* glass towers in the fog, seen from above */
        .font = F98_FACE_SANS | F98_FONT_MONO,
        .title_font = F98_FACE_SANS | F98_FONT_MONO,
        .background = F98_BG_TOWERS, .frame = F98_FRAME_MIST, .select = F98_SEL_TRAIL,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_GLASS,
        .bg_top = C(0x0C2468), .bg_bottom = C(0x02051C), .pattern = C(0x58A0FF),
        .panel = C(0x080C20), .border = C(0x6880D0),
        .text = C(0xC8D4F8), .dim = C(0xA4B4E8), .accent = C(0x90D0FF), .accent2 = C(0xC0A0FF),
        .sel_bg = C(0x1C2860), .sel_text = C(0xFFFFFF),
        .good = C(0x70D8E8), .warn = C(0xF0C878), .bad = C(0xFF7890),
        .clock_top = C(0xFFFFFF), .clock_bottom = C(0xD8E4FF), .clock_ghost = 0,
        .pieces = glasses,
    },
    {
        .name = "Wave", /* silk ribbons on a calm gradient */
        .font = F98_FACE_SANS,
        .title_font = F98_FACE_SANS,
        .background = F98_BG_WAVE, .frame = F98_FRAME_SILK, .select = F98_SEL_SHINE,
        .clock = F98_CLOCK_THIN, .cell = F98_CELL_BEVEL,
        .bg_top = C(0x0C1440), .bg_bottom = C(0x0C5078), .pattern = C(0x90D8F0),
        .panel = C(0x081C3C), .border = C(0x90B8D8),
        .text = C(0xE4F0FC), .dim = C(0xB4CCE4), .accent = C(0xFFFFFF), .accent2 = C(0xA0E4FF),
        .sel_bg = C(0x2874AC), .sel_text = C(0xFFFFFF),
        .good = C(0xA0F0C8), .warn = C(0xFFD080), .bad = C(0xFF98A0),
        .clock_top = C(0xFFFFFF), .clock_bottom = C(0xFFFFFF), .clock_ghost = 0,
        .pieces = bright,
    },
};
const uint8_t f98_theme_count = sizeof f98_themes / sizeof f98_themes[0];
