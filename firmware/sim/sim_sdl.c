/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * F98 OS in a window (SDL2).
 *
 * The screen is shown enlarged on a piece of pretend keyboard. The mouse wheel
 * is the knob; the arrow keys, Enter, Esc and Space are the keyboard's own.
 */
#include <SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "../core/f98_data.h"
#include "../core/f98_font.h"
#include "../slots/sim_slots.h"
#include "sim_hal.h"

#define ZOOM (F98_W > 200 ? 4 : 5)
#define MARGIN 32
#define LEGEND_W 330
#define LEGEND_H 440
#define SCREEN_W (F98_W * ZOOM)
#define SCREEN_H (F98_H * ZOOM)
#define WIN_W (SCREEN_W + LEGEND_W + 3 * MARGIN)
#define WIN_H ((SCREEN_H > LEGEND_H ? SCREEN_H : LEGEND_H) + 2 * MARGIN)

static SDL_Renderer *ren;
static char save_path[1024];

static int draw_text(int x, int y, int zoom, const char *s)
{
    const f98_face_t *f = &f98_faces[F98_FACE_SANS];
    for (; *s; s++) {
        int g = (uint8_t)*s - f->first;
        if (g < 0 || g > f->last - f->first)
            g = 0;
        for (int r = 0; r < f->rows; r++)
            for (int c = 0; c < f->widths[g]; c++)
                if (f->bits[g * f->rows + r] & (0x80 >> c)) {
                    SDL_Rect p = {x + c * zoom, y + r * zoom, zoom, zoom};
                    SDL_RenderFillRect(ren, &p);
                }
        x += (f->widths[g] + 1) * zoom;
    }
    return x;
}

static void draw_legend(int x, int y)
{
    static const char *const rows[][2] = {
        {"Hold, L", "hold: menu, drop"},
        {"Wheel, [ ]", "turn knob"},
        {"Click, K", "press knob"},
        {"Arrows", "move"},
        {"Enter, Esc", "choose, back"},
        {"Space", "drop, choose"},
        {"", ""},
        {"C  N  W", "Caps, Num, Win lock"},
        {"M", "USB, 2.4G, Bluetooth"},
        {"B  G", "battery, charging"},
        {"F", "Fn: next effect"},
        {"T", "clock set or not"},
        {"P", "save screenshot"},
    };
    SDL_SetRenderDrawColor(ren, 235, 238, 242, 255);
    draw_text(x, y, 3, "F98 OS simulator");
    y += 44;
    for (size_t i = 0; i < sizeof rows / sizeof rows[0]; i++, y += 26) {
        SDL_SetRenderDrawColor(ren, 120, 200, 240, 255);
        draw_text(x, y, 2, rows[i][0]);
        SDL_SetRenderDrawColor(ren, 190, 196, 205, 255);
        draw_text(x + 128, y, 2, rows[i][1]);
    }
    y += 10;
    SDL_SetRenderDrawColor(ren, 130, 138, 148, 255);
    draw_text(x, y, 2, sim.capture ? "Keys: used by the screen" : "Keys: go to the computer");
}

static void read_clock(void)
{
    time_t now = time(NULL);
    struct tm *t = localtime(&now);
    f98_status_t *s = &sim.status;
    s->year = (uint16_t)(t->tm_year + 1900);
    s->month = (uint8_t)(t->tm_mon + 1);
    s->day = (uint8_t)t->tm_mday;
    s->weekday = (uint8_t)t->tm_wday;
    s->hour = (uint8_t)t->tm_hour;
    s->minute = (uint8_t)t->tm_min;
    s->second = (uint8_t)t->tm_sec;
}

static void knob(f98_input_t in)
{
    if (!f98_os_event(in, true))
        printf("knob: left to the keyboard (volume)\n");
}

static void screenshot(void)
{
    static int n;
    char name[64];
    snprintf(name, sizeof name, "f98os-%dx%d-%02d.png", F98_W, F98_H, ++n);
    printf("%s %s\n", sim_write_png(name, sim.fb, F98_W, F98_H, 4) ? "wrote" : "cannot write", name);
}

/* Keys that change the pretend keyboard. */
static void control(SDL_Keycode k)
{
    f98_status_t *s = &sim.status;
    switch (k) {
    case SDLK_LEFTBRACKET: knob(F98_IN_KNOB_LEFT); break;
    case SDLK_RIGHTBRACKET: knob(F98_IN_KNOB_RIGHT); break;
    case SDLK_k: knob(F98_IN_KNOB_PRESS); break;
    case SDLK_l: knob(F98_IN_KNOB_LONG); break;
    case SDLK_c: s->locks ^= F98_LOCK_CAPS; break;
    case SDLK_n: s->locks ^= F98_LOCK_NUM; break;
    case SDLK_w: s->locks ^= F98_LOCK_WIN; break;
    case SDLK_m: s->conn = (uint8_t)((s->conn + 1) % F98_CONN_COUNT); break;
    case SDLK_b: s->battery = s->battery < 15 ? 100 : (uint8_t)(s->battery - 14); break;
    case SDLK_g: s->charging = !s->charging; break;
    case SDLK_f: sim.set[F98_SET_EFFECT] = (uint8_t)((sim.set[F98_SET_EFFECT] + 1) % f98_effect_count); break;
    case SDLK_t: s->time_valid = !s->time_valid; break;
    case SDLK_p: screenshot(); break;
    default: break;
    }
}

static int os_key(SDL_Keycode k)
{
    switch (k) {
    case SDLK_UP: return F98_IN_UP;
    case SDLK_DOWN: return F98_IN_DOWN;
    case SDLK_LEFT: return F98_IN_LEFT;
    case SDLK_RIGHT: return F98_IN_RIGHT;
    case SDLK_RETURN:
    case SDLK_KP_ENTER: return F98_IN_ENTER;
    case SDLK_ESCAPE: return F98_IN_ESC;
    case SDLK_SPACE: return F98_IN_SPACE;
    default: return -1;
    }
}

static void load_file(void)
{
    FILE *f = fopen(save_path, "rb");
    if (!f)
        return;
    sim.has_save = fread(sim.save, 1, sizeof sim.save, f) == sizeof sim.save;
    fclose(f);
}

static void save_file(void)
{
    FILE *f = fopen(save_path, "wb");
    if (!f)
        return;
    fwrite(sim.save, 1, sizeof sim.save, f);
    fclose(f);
}

int main(int argc, char **argv)
{
    if (argc > 2 && !strcmp(argv[1], "--slots")) { /* folder with slot1.f98a and so on */
        if (!sim_slots_load(argv[2]))
            return 1;
        argc -= 2;
        argv += 2;
    }
    int frames = argc > 2 && !strcmp(argv[1], "--frames") ? atoi(argv[2]) : -1; /* for tests */
    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        fprintf(stderr, "SDL: %s\n", SDL_GetError());
        return 1;
    }
    char *base = SDL_GetBasePath(); /* settings live next to the program */
    snprintf(save_path, sizeof save_path, "%sf98sim-%dx%d.settings", base ? base : "", F98_W, F98_H);
    SDL_free(base);

    SDL_Window *win = SDL_CreateWindow("F98 OS simulator", SDL_WINDOWPOS_CENTERED,
                                       SDL_WINDOWPOS_CENTERED, WIN_W, WIN_H, 0);
    ren = win ? SDL_CreateRenderer(win, -1, SDL_RENDERER_PRESENTVSYNC) : NULL;
    if (win && !ren)
        ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_SOFTWARE);
    SDL_Texture *tex = ren ? SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB565,
                                               SDL_TEXTUREACCESS_STREAMING, F98_W, F98_H) : NULL;
    if (!tex) {
        fprintf(stderr, "SDL: %s\n", SDL_GetError());
        return 1;
    }

    sim_reset();
    sim.entropy = (uint32_t)time(NULL);
    load_file();
    read_clock();
    f98_os_init();
    unsigned saves = sim.saves;
    uint32_t pressed_at = 0, start = SDL_GetTicks();
    bool pressed = false, long_done = false;

    for (bool quit = false; !quit && frames != 0; frames -= frames > 0) {
        SDL_Event e;
        while (SDL_PollEvent(&e)) {
            switch (e.type) {
            case SDL_QUIT: quit = true; break;
            case SDL_KEYDOWN: {
                int in = os_key(e.key.keysym.sym);
                if (e.key.repeat)
                    break;
                if (in >= 0)
                    f98_os_event((f98_input_t)in, true);
                else
                    control(e.key.keysym.sym);
                break;
            }
            case SDL_KEYUP: {
                int in = os_key(e.key.keysym.sym);
                if (in >= 0)
                    f98_os_event((f98_input_t)in, false);
                break;
            }
            case SDL_MOUSEWHEEL:
                for (int i = 0; i < abs(e.wheel.y); i++)
                    knob(e.wheel.y > 0 ? F98_IN_KNOB_LEFT : F98_IN_KNOB_RIGHT);
                break;
            case SDL_MOUSEBUTTONDOWN:
                pressed = true;
                long_done = false;
                pressed_at = SDL_GetTicks();
                break;
            case SDL_MOUSEBUTTONUP:
                if (pressed && !long_done)
                    knob(F98_IN_KNOB_PRESS);
                pressed = false;
                break;
            }
        }
        if (pressed && !long_done && SDL_GetTicks() - pressed_at > 600) {
            long_done = true;
            knob(F98_IN_KNOB_LONG);
        }
        read_clock();
        sim_tick(SDL_GetTicks() - start - sim.ms);
        if (sim.saves != saves) {
            saves = sim.saves;
            save_file();
        }

        SDL_UpdateTexture(tex, NULL, sim.fb, F98_W * 2);
        SDL_SetRenderDrawColor(ren, 34, 37, 42, 255);
        SDL_RenderClear(ren);
        int x = MARGIN, y = (WIN_H - SCREEN_H) / 2;
        SDL_Rect bezel = {x - 12, y - 12, SCREEN_W + 24, SCREEN_H + 24};
        SDL_SetRenderDrawColor(ren, 8, 9, 10, 255);
        SDL_RenderFillRect(ren, &bezel);
        SDL_Rect screen = {x, y, SCREEN_W, SCREEN_H};
        /* The backlight setting darkens the picture. */
        Uint8 light = (Uint8)(115 + 35 * (sim.set[F98_SET_SCREEN] > 4 ? 4 : sim.set[F98_SET_SCREEN]));
        SDL_SetTextureColorMod(tex, light, light, light);
        SDL_RenderCopy(ren, tex, NULL, &screen);
        draw_legend(SCREEN_W + 2 * MARGIN, (WIN_H - LEGEND_H) / 2);
        if (frames == 1 && argc > 3) { /* --frames N FILE: picture of the window */
            SDL_Surface *pic = SDL_CreateRGBSurfaceWithFormat(0, WIN_W, WIN_H, 24, SDL_PIXELFORMAT_RGB24);
            SDL_RenderReadPixels(ren, NULL, SDL_PIXELFORMAT_RGB24, pic->pixels, pic->pitch);
            SDL_SaveBMP(pic, argv[3]);
            SDL_FreeSurface(pic);
        }
        SDL_RenderPresent(ren);
        SDL_Delay(4);
    }
    if (saves != sim.saves || sim.has_save)
        save_file();
    SDL_Quit();
    return sim.faults != 0;
}
