#!/usr/bin/env python3
"""Тренажёр уклонения от атак (как в Undertale) в терминале."""

import curses
import random
import time

FIELD_W = 40
FIELD_H = 20
PLAYER = "O"
BULLET = "*"


def main(stdscr):
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(50)

    px, py = FIELD_W // 2, FIELD_H // 2
    bullets = []
    score = 0
    lives = 3
    start = time.time()

    while True:
        key = stdscr.getch()
        if key == curses.KEY_LEFT and px > 0:
            px -= 1
        elif key == curses.KEY_RIGHT and px < FIELD_W - 1:
            px += 1
        elif key == curses.KEY_UP and py > 0:
            py -= 1
        elif key == curses.KEY_DOWN and py < FIELD_H - 1:
            py += 1
        elif key == ord("q"):
            break

        # Spawn bullets
        if random.random() < 0.3:
            bx = random.randrange(FIELD_W)
            bullets.append([bx, 0])

        # Move bullets
        new_bullets = []
        for b in bullets:
            b[1] += 1
            if b[1] < FIELD_H:
                new_bullets.append(b)
            else:
                score += 1
        bullets = new_bullets

        # Collision
        for b in bullets:
            if b[0] == px and b[1] == py:
                lives -= 1
                bullets.remove(b)
                if lives <= 0:
                    stdscr.clear()
                    stdscr.addstr(FIELD_H // 2, FIELD_W // 2 - 5, "GAME OVER")
                    stdscr.addstr(FIELD_H // 2 + 1, FIELD_W // 2 - 8, f"Score: {score}")
                    stdscr.refresh()
                    time.sleep(2)
                    return

        # Draw
        stdscr.clear()
        for y in range(FIELD_H):
            for x in range(FIELD_W):
                ch = " "
                for b in bullets:
                    if b[0] == x and b[1] == y:
                        ch = BULLET
                if x == px and y == py:
                    ch = PLAYER
                stdscr.addch(y, x, ch)
        stdscr.addstr(FIELD_H, 0, f"Score: {score}  Lives: {lives}  Time: {int(time.time()-start)}s  (q to quit)")
        stdscr.refresh()


if __name__ == "__main__":
    curses.wrapper(main)
