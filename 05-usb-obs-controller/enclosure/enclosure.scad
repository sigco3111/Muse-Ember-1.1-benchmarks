// SHOOT 01 케이스 — 파라메트릭 OpenSCAD 원본
// 단위 mm. 원점: 케이스 중심(x,y), 바닥(z=0).
// 치수 근거는 DIMENSIONS.md 참조. STL은 tools/generate_stl.py로도 재생성할 수 있다
// (OpenSCAD가 없는 환경용). 두 경로의 주요 치수는 동일하게 맞춘다.

/* ---------- 파라미터 ---------- */
case_w   = 96;    // X (좌우)
case_d   = 64;    // Y (깊이, +Y가 앞면)
lower_h  = 21;    // 하부 쉘 높이
lid_t    = 3;     // 리드 두께
wall_t   = 2.4;   // 벽 두께
floor_t  = 2.4;   // 바닥 두께
corner_inset = 6; // 나사 위치 (모서리에서 안쪽)

// Pico (데이터시트: 51 x 21 x 1mm)
pico_len = 51; pico_wid = 21;
pico_cx = -16; pico_cy = -12;        // 케이스 좌표계 중심
pico_hole_dx = 19.5;                 // 길이 방향 장착홀 중심 오프셋 (추정치, 실측 대조 필요)
pico_hole_dy = 17.78 / 2;            // 폭 방향 간격 17.78mm (데이터시트 Fig.3)
pico_top_z = floor_t + 6;            // 스탠드오프 6mm + 기판 1mm 상면

// OLED (Adafruit 326: PCB 29.2 x 26.7, 화면 26.6 x 19)
oled_cx = -24; oled_cy = 2;
oled_win_w = 28.6; oled_win_d = 21.0;   // 화면 + 클리어런스 1mm씩

// 버튼 구멍 (12x12 택트 + 클리어런스)
btn_hole = 12.5;
btn_y = 22;
led_d = 3.4;
screw_clear_d = 3.4; // M3 클리어런스

usb_cut_w = 10; usb_cut_z0 = 7.5; usb_cut_z1 = 12.5; // 뒷벽 USB 컷아웃 (Pico 중심 x)

module box_at(cx, cy, z0, sx, sy, z1) {
  translate([cx - sx/2, cy - sy/2, z0]) cube([sx, sy, z1 - z0]);
}

/* ---------- 하부 쉘 ---------- */
module bottom_shell() {
  difference() {
    union() {
      // 바닥
      box_at(0, 0, 0, case_w, case_d, floor_t);
      // 벽 4면
      box_at(0,  case_d/2 - wall_t/2, floor_t, case_w, wall_t, lower_h); // 앞
      box_at(0, -case_d/2 + wall_t/2, floor_t, case_w, wall_t, lower_h); // 뒤 (USB 컷아웃은 아래에서 차감)
      box_at(-case_w/2 + wall_t/2, 0, floor_t, wall_t, case_d - 2*wall_t, lower_h);
      box_at( case_w/2 - wall_t/2, 0, floor_t, wall_t, case_d - 2*wall_t, lower_h);
      // Pico 스탠드오프 4개 (원기둥)
      for (dx = [-pico_hole_dx, pico_hole_dx])
        for (dy = [-pico_hole_dy, pico_hole_dy])
          translate([pico_cx + dx, pico_cy + dy, floor_t])
            cylinder(h = pico_top_z - 1 - floor_t, d = 6);
      // OLED 지지 레일 2개
      box_at(oled_cx, oled_cy - 13.3, floor_t, 30, 2.5, 14.0);
      box_at(oled_cx, oled_cy + 13.3, floor_t, 30, 2.5, 14.0);
      // 나사 보스 4개 (M3 구멍은 아래에서 차감)
      for (sx = [-1, 1]) for (sy = [-1, 1])
        translate([sx * (case_w/2 - corner_inset), sy * (case_d/2 - corner_inset), floor_t])
          cylinder(h = lower_h - floor_t, d = 7);
    }
    // USB 컷아웃 (뒷벽)
    translate([pico_cx - usb_cut_w/2, -case_d/2 - 1, usb_cut_z0])
      cube([usb_cut_w, wall_t + 2, usb_cut_z1 - usb_cut_z0]);
    // M3 구멍
    for (sx = [-1, 1]) for (sy = [-1, 1])
      translate([sx * (case_w/2 - corner_inset), sy * (case_d/2 - corner_inset), floor_t - 1])
        cylinder(h = lower_h, d = 3.2);
  }
}

/* ---------- 리드 ---------- */
module lid() {
  difference() {
    box_at(0, 0, lower_h, case_w, case_d, lower_h + lid_t);
    // OLED 창
    box_at(oled_cx, oled_cy, lower_h - 1, oled_win_w, oled_win_d, lower_h + lid_t + 1);
    // 버튼 구멍: SCENE- / SCENE+ / SNAP / REC(앞줄)
    for (bx = [-12, 1, 14, 30])
      box_at(bx, btn_y, lower_h - 1, btn_hole + (bx == 30 ? 3.5 : 0), btn_hole + (bx == 30 ? 3.5 : 0), lower_h + lid_t + 1);
    // LED 구멍
    translate([42, 12, lower_h - 1]) cylinder(h = lid_t + 2, d = led_d);
    // 나사 클리어런스
    for (sx = [-1, 1]) for (sy = [-1, 1])
      translate([sx * (case_w/2 - corner_inset), sy * (case_d/2 - corner_inset), lower_h - 1])
        cylinder(h = lid_t + 2, d = screw_clear_d);
  }
}

bottom_shell();
lid();  // 조립 위치(z=lower_h..)로 렌더링. 슬라이서에서 분리해 출력
