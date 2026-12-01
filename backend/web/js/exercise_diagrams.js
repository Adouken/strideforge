const P_STAND_BASE = {
  head: [101, 21],
  shoulder: [100, 33],
  hip: [98, 62],
  elbowF: [104, 49],
  handF: [106, 64],
  elbowB: [94, 49],
  handB: [92, 64],
  kneeF: [102, 86],
  ankleF: [100, 109],
  toeF: [109, 111],
  kneeB: [95, 86],
  ankleB: [93, 109],
  toeB: [102, 111],
};

function pose(overrides) {
  return { ...P_STAND_BASE, ...overrides };
}

export const EXERCISE_DIAGRAMS = {
  split_squat: {
    prop: "bench_back",
    equip: "db_hands",
    highlight: ["thighF", "hip"],
    arrow: [112, 54, 112, 80],
    dur: 2.6,
    start: pose({
      head: [110, 21],
      shoulder: [108, 33],
      hip: [104, 62],
      elbowF: [110, 49],
      handF: [110, 65],
      elbowB: [100, 49],
      handB: [98, 65],
      kneeF: [118, 86],
      ankleF: [122, 109],
      toeF: [131, 111],
      kneeB: [76, 94],
      ankleB: [56, 86],
      toeB: [47, 86],
    }),
    end: pose({
      head: [115, 44],
      shoulder: [112, 56],
      hip: [102, 85],
      elbowF: [113, 72],
      handF: [112, 88],
      elbowB: [103, 72],
      handB: [100, 88],
      kneeF: [125, 88],
      ankleF: [122, 109],
      toeF: [131, 111],
      kneeB: [76, 105],
      ankleB: [56, 86],
      toeB: [47, 86],
    }),
  },

  single_leg_rdl: {
    prop: "none",
    equip: "db_hands",
    highlight: ["thighF", "hip", "torso"],
    arrow: [116, 36, 144, 56],
    dur: 2.8,
    start: pose({
      head: [100, 20],
      shoulder: [99, 32],
      hip: [96, 62],
      elbowF: [103, 48],
      handF: [104, 64],
      elbowB: [95, 48],
      handB: [95, 64],
      kneeF: [98, 86],
      ankleF: [96, 109],
      toeF: [105, 111],
      kneeB: [88, 88],
      ankleB: [80, 100],
      toeB: [78, 106],
    }),
    end: pose({
      head: [142, 60],
      shoulder: [130, 62],
      hip: [94, 63],
      elbowF: [130, 77],
      handF: [128, 93],
      elbowB: [126, 77],
      handB: [124, 93],
      kneeF: [98, 86],
      ankleF: [96, 109],
      toeF: [105, 111],
      kneeB: [64, 62],
      ankleB: [38, 62],
      toeB: [36, 69],
    }),
  },

  calf_raise: {
    prop: "step_center",
    equip: "db_hands",
    highlight: ["shinF", "ankleF"],
    arrow: [134, 98, 134, 72],
    dur: 2.2,
    start: pose({
      head: [104, 19],
      shoulder: [102, 31],
      hip: [99, 60],
      elbowF: [106, 47],
      handF: [107, 63],
      elbowB: [96, 47],
      handB: [96, 63],
      kneeF: [103, 83],
      ankleF: [98, 104],
      toeF: [108, 95],
      kneeB: [86, 86],
      ankleB: [76, 98],
      toeB: [74, 104],
    }),
    end: pose({
      head: [105, 8],
      shoulder: [103, 19],
      hip: [101, 47],
      elbowF: [107, 35],
      handF: [108, 51],
      elbowB: [97, 35],
      handB: [97, 51],
      kneeF: [104, 69],
      ankleF: [104, 85],
      toeF: [108, 95],
      kneeB: [88, 74],
      ankleB: [78, 86],
      toeB: [76, 92],
    }),
  },

  lateral_hip: {
    prop: "mat",
    equip: "band_legs",
    highlight: ["thighF", "hip"],
    arrow: [148, 96, 148, 64],
    dur: 2.4,
    start: pose({
      head: [48, 97],
      shoulder: [66, 99],
      elbowF: [72, 109],
      handF: [88, 109],
      elbowB: [56, 108],
      handB: [46, 104],
      hip: [106, 102],
      kneeF: [135, 101],
      ankleF: [164, 103],
      toeF: [166, 96],
      kneeB: [135, 105],
      ankleB: [164, 107],
      toeB: [166, 100],
    }),
    end: pose({
      head: [48, 97],
      shoulder: [66, 99],
      elbowF: [72, 109],
      handF: [88, 109],
      elbowB: [56, 108],
      handB: [46, 104],
      hip: [106, 102],
      kneeF: [131, 83],
      ankleF: [158, 64],
      toeF: [161, 58],
      kneeB: [135, 105],
      ankleB: [164, 107],
      toeB: [166, 100],
    }),
  },

  side_plank_dip: {
    prop: "mat",
    equip: "none",
    highlight: ["torso", "hip"],
    arrow: [104, 80, 104, 102],
    dur: 2.6,
    start: pose({
      head: [42, 79],
      shoulder: [50, 90],
      elbowF: [48, 109],
      handF: [64, 109],
      elbowB: [58, 78],
      handB: [70, 84],
      hip: [104, 85],
      kneeF: [134, 97],
      ankleF: [162, 108],
      toeF: [164, 100],
      kneeB: [134, 99],
      ankleB: [162, 109],
      toeB: [164, 101],
    }),
    end: pose({
      head: [42, 82],
      shoulder: [50, 93],
      elbowF: [48, 109],
      handF: [64, 109],
      elbowB: [62, 86],
      handB: [76, 92],
      hip: [104, 107],
      kneeF: [134, 107],
      ankleF: [162, 109],
      toeF: [164, 101],
      kneeB: [134, 108],
      ankleB: [162, 109],
      toeB: [164, 102],
    }),
  },

  hip_thrust: {
    prop: "bench_hip",
    equip: "barbell_hip",
    highlight: ["hip", "thighF"],
    arrow: [106, 102, 106, 76],
    dur: 2.6,
    start: pose({
      head: [52, 74],
      shoulder: [66, 84],
      elbowF: [80, 96],
      handF: [94, 100],
      elbowB: [76, 96],
      handB: [90, 100],
      hip: [95, 105],
      kneeF: [129, 86],
      ankleF: [134, 110],
      toeF: [143, 111],
      kneeB: [127, 87],
      ankleB: [132, 110],
      toeB: [141, 111],
    }),
    end: pose({
      head: [52, 74],
      shoulder: [66, 84],
      elbowF: [82, 84],
      handF: [100, 81],
      elbowB: [78, 84],
      handB: [96, 81],
      hip: [102, 81],
      kneeF: [134, 81],
      ankleF: [134, 110],
      toeF: [143, 111],
      kneeB: [132, 82],
      ankleB: [132, 110],
      toeB: [141, 111],
    }),
  },

  step_up: {
    prop: "step_front",
    equip: "db_hands",
    highlight: ["thighF", "hip"],
    arrow: [112, 70, 122, 42],
    dur: 2.4,
    start: pose({
      head: [98, 28],
      shoulder: [94, 40],
      hip: [86, 68],
      elbowF: [98, 56],
      handF: [100, 72],
      elbowB: [86, 56],
      handB: [84, 72],
      kneeF: [122, 68],
      ankleF: [124, 85],
      toeF: [133, 85],
      kneeB: [82, 89],
      ankleB: [76, 109],
      toeB: [84, 111],
    }),
    end: pose({
      head: [123, 8],
      shoulder: [122, 18],
      hip: [122, 46],
      elbowF: [128, 34],
      handF: [129, 49],
      elbowB: [115, 34],
      handB: [114, 49],
      kneeF: [124, 65],
      ankleF: [124, 85],
      toeF: [133, 85],
      kneeB: [145, 50],
      ankleB: [140, 72],
      toeB: [147, 74],
    }),
  },

  soleus_calf_raise: {
    prop: "chair",
    equip: "db_knee",
    highlight: ["shinF", "ankleF"],
    arrow: [108, 86, 108, 66],
    dur: 2.3,
    start: pose({
      head: [70, 32],
      shoulder: [69, 45],
      hip: [70, 78],
      elbowF: [84, 64],
      handF: [100, 76],
      elbowB: [74, 64],
      handB: [88, 76],
      kneeF: [106, 82],
      ankleF: [104, 107],
      toeF: [115, 101],
      kneeB: [102, 82],
      ankleB: [102, 102],
      toeB: [111, 102],
    }),
    end: pose({
      head: [70, 32],
      shoulder: [69, 45],
      hip: [70, 78],
      elbowF: [84, 58],
      handF: [102, 68],
      elbowB: [74, 58],
      handB: [90, 68],
      kneeF: [106, 70],
      ankleF: [107, 92],
      toeF: [115, 101],
      kneeB: [102, 74],
      ankleB: [102, 102],
      toeB: [111, 102],
    }),
  },

  hamstring_curl: {
    prop: "mat",
    equip: "ball_feet",
    highlight: ["thighF", "hip"],
    arrow: [152, 82, 126, 82],
    dur: 2.6,
    start: pose({
      head: [40, 103],
      shoulder: [54, 106],
      elbowF: [68, 108],
      handF: [84, 109],
      elbowB: [66, 108],
      handB: [80, 109],
      hip: [94, 89],
      kneeF: [128, 92],
      ankleF: [162, 95],
      toeF: [166, 88],
      kneeB: [128, 94],
      ankleB: [162, 96],
      toeB: [166, 89],
    }),
    end: pose({
      head: [40, 103],
      shoulder: [54, 106],
      elbowF: [68, 108],
      handF: [84, 109],
      elbowB: [66, 108],
      handB: [80, 109],
      hip: [94, 83],
      kneeF: [118, 67],
      ankleF: [134, 94],
      toeF: [140, 88],
      kneeB: [116, 69],
      ankleB: [132, 95],
      toeB: [138, 89],
    }),
  },

  dead_bug: {
    prop: "mat",
    equip: "db_overhead",
    highlight: ["torso", "hip"],
    arrow: [142, 78, 168, 98],
    dur: 3.0,
    start: pose({
      head: [44, 103],
      shoulder: [60, 106],
      elbowF: [60, 89],
      handF: [60, 72],
      elbowB: [58, 90],
      handB: [58, 74],
      hip: [104, 106],
      kneeF: [106, 82],
      ankleF: [132, 82],
      toeF: [136, 76],
      kneeB: [103, 84],
      ankleB: [129, 84],
      toeB: [133, 78],
    }),
    end: pose({
      head: [44, 103],
      shoulder: [60, 106],
      elbowF: [42, 100],
      handF: [24, 98],
      elbowB: [60, 90],
      handB: [60, 74],
      hip: [104, 106],
      kneeF: [134, 101],
      ankleF: [164, 103],
      toeF: [168, 96],
      kneeB: [104, 83],
      ankleB: [130, 83],
      toeB: [134, 77],
    }),
  },

  squat: {
    prop: "none",
    equip: "db_goblet",
    highlight: ["thighF", "hip"],
    arrow: [86, 62, 86, 90],
    dur: 2.8,
    start: pose({
      head: [103, 20],
      shoulder: [101, 32],
      hip: [98, 62],
      elbowF: [110, 44],
      handF: [116, 38],
      elbowB: [106, 44],
      handB: [114, 38],
      kneeF: [104, 86],
      ankleF: [102, 109],
      toeF: [112, 111],
      kneeB: [100, 86],
      ankleB: [98, 109],
      toeB: [108, 111],
    }),
    end: pose({
      head: [105, 48],
      shoulder: [97, 60],
      hip: [76, 88],
      elbowF: [109, 73],
      handF: [115, 65],
      elbowB: [105, 73],
      handB: [113, 65],
      kneeF: [118, 86],
      ankleF: [102, 109],
      toeF: [112, 111],
      kneeB: [114, 86],
      ankleB: [98, 109],
      toeB: [108, 111],
    }),
  },

  reverse_lunge: {
    prop: "none",
    equip: "db_hands",
    highlight: ["thighF", "hip"],
    arrow: [84, 92, 60, 108],
    dur: 2.6,
    start: pose({
      head: [120, 20],
      shoulder: [118, 32],
      hip: [116, 62],
      elbowF: [122, 48],
      handF: [122, 64],
      elbowB: [113, 48],
      handB: [113, 64],
      kneeF: [122, 86],
      ankleF: [122, 109],
      toeF: [131, 111],
      kneeB: [116, 86],
      ankleB: [116, 109],
      toeB: [125, 111],
    }),
    end: pose({
      head: [104, 42],
      shoulder: [102, 54],
      hip: [98, 84],
      elbowF: [105, 70],
      handF: [105, 86],
      elbowB: [96, 70],
      handB: [95, 86],
      kneeF: [124, 88],
      ankleF: [122, 109],
      toeF: [131, 111],
      kneeB: [82, 105],
      ankleB: [58, 104],
      toeB: [62, 111],
    }),
  },

  bent_calf_hold: {
    prop: "wall_left",
    equip: "db_hands",
    highlight: ["shinF", "ankleF"],
    arrow: [114, 98, 114, 80],
    dur: 2.4,
    start: pose({
      head: [94, 21],
      shoulder: [92, 33],
      hip: [94, 62],
      elbowF: [72, 40],
      handF: [52, 40],
      elbowB: [96, 48],
      handB: [97, 64],
      kneeF: [104, 82],
      ankleF: [100, 101],
      toeF: [108, 110],
      kneeB: [84, 84],
      ankleB: [74, 96],
      toeB: [72, 102],
    }),
    end: pose({
      head: [94, 18],
      shoulder: [92, 30],
      hip: [94, 59],
      elbowF: [72, 38],
      handF: [52, 39],
      elbowB: [96, 45],
      handB: [97, 61],
      kneeF: [105, 79],
      ankleF: [102, 98],
      toeF: [108, 110],
      kneeB: [84, 82],
      ankleB: [74, 94],
      toeB: [72, 100],
    }),
  },

  tibialis_raise: {
    prop: "wall_left",
    equip: "none",
    highlight: ["shinF", "ankleF"],
    arrow: [124, 108, 116, 92],
    dur: 2.2,
    start: pose({
      head: [66, 25],
      shoulder: [62, 37],
      elbowF: [64, 53],
      handF: [66, 68],
      elbowB: [60, 53],
      handB: [60, 68],
      hip: [63, 66],
      kneeF: [87, 88],
      ankleF: [110, 109],
      toeF: [122, 111],
      kneeB: [84, 88],
      ankleB: [106, 109],
      toeB: [118, 111],
    }),
    end: pose({
      head: [66, 25],
      shoulder: [62, 37],
      elbowF: [64, 53],
      handF: [66, 68],
      elbowB: [60, 53],
      handB: [60, 68],
      hip: [63, 66],
      kneeF: [87, 88],
      ankleF: [110, 109],
      toeF: [117, 98],
      kneeB: [84, 88],
      ankleB: [106, 109],
      toeB: [113, 98],
    }),
  },

  bird_dog: {
    prop: "mat",
    equip: "none",
    highlight: ["torso", "hip"],
    arrow: [144, 68, 174, 68],
    dur: 2.8,
    start: pose({
      head: [134, 72],
      shoulder: [122, 80],
      elbowF: [124, 95],
      handF: [124, 110],
      elbowB: [119, 95],
      handB: [119, 110],
      hip: [74, 82],
      kneeF: [76, 108],
      ankleF: [52, 109],
      toeF: [46, 104],
      kneeB: [72, 108],
      ankleB: [48, 109],
      toeB: [42, 104],
    }),
    end: pose({
      head: [134, 72],
      shoulder: [122, 80],
      elbowF: [142, 78],
      handF: [162, 76],
      elbowB: [120, 95],
      handB: [120, 110],
      hip: [74, 82],
      kneeF: [76, 108],
      ankleF: [52, 109],
      toeF: [46, 104],
      kneeB: [50, 81],
      ankleB: [26, 80],
      toeB: [24, 87],
    }),
  },

  pogo_hop: {
    prop: "none",
    equip: "none",
    highlight: ["shinF", "ankleF"],
    arrow: [126, 98, 126, 68],
    dur: 1.2,
    start: pose({
      head: [101, 23],
      shoulder: [100, 35],
      hip: [98, 63],
      elbowF: [108, 49],
      handF: [113, 44],
      elbowB: [92, 49],
      handB: [88, 44],
      kneeF: [105, 86],
      ankleF: [100, 105],
      toeF: [108, 111],
      kneeB: [101, 86],
      ankleB: [96, 105],
      toeB: [104, 111],
    }),
    end: pose({
      head: [101, 8],
      shoulder: [100, 19],
      hip: [98, 47],
      elbowF: [108, 32],
      handF: [113, 27],
      elbowB: [92, 32],
      handB: [88, 27],
      kneeF: [102, 68],
      ankleF: [100, 88],
      toeF: [108, 86],
      kneeB: [98, 68],
      ankleB: [96, 88],
      toeB: [104, 86],
    }),
  },

  split_stance_rdl: {
    prop: "none",
    equip: "db_hands",
    highlight: ["thighF", "hip"],
    arrow: [88, 56, 70, 72],
    dur: 2.6,
    start: pose({
      head: [105, 20],
      shoulder: [103, 32],
      hip: [100, 62],
      elbowF: [106, 48],
      handF: [107, 64],
      elbowB: [96, 48],
      handB: [96, 64],
      kneeF: [108, 86],
      ankleF: [107, 109],
      toeF: [116, 111],
      kneeB: [94, 86],
      ankleB: [86, 104],
      toeB: [90, 111],
    }),
    end: pose({
      head: [128, 44],
      shoulder: [116, 49],
      hip: [74, 66],
      elbowF: [116, 67],
      handF: [115, 84],
      elbowB: [110, 67],
      handB: [109, 84],
      kneeF: [109, 88],
      ankleF: [107, 109],
      toeF: [116, 111],
      kneeB: [86, 88],
      ankleB: [86, 104],
      toeB: [90, 111],
    }),
  },

  adductor_plank: {
    prop: "bench_right",
    equip: "none",
    highlight: ["thighF", "hip"],
    arrow: [94, 100, 94, 78],
    dur: 2.6,
    start: pose({
      head: [40, 82],
      shoulder: [46, 92],
      elbowF: [44, 109],
      handF: [58, 109],
      elbowB: [56, 84],
      handB: [66, 88],
      hip: [94, 98],
      kneeF: [122, 93],
      ankleF: [148, 87],
      toeF: [152, 81],
      kneeB: [116, 106],
      ankleB: [134, 108],
      toeB: [138, 102],
    }),
    end: pose({
      head: [40, 79],
      shoulder: [46, 90],
      elbowF: [44, 109],
      handF: [58, 109],
      elbowB: [56, 80],
      handB: [68, 84],
      hip: [94, 86],
      kneeF: [122, 87],
      ankleF: [148, 87],
      toeF: [152, 81],
      kneeB: [122, 95],
      ankleB: [148, 96],
      toeB: [152, 90],
    }),
  },

  single_leg_calf_pow: {
    prop: "none",
    equip: "db_hands",
    highlight: ["shinF", "ankleF"],
    arrow: [120, 102, 120, 76],
    dur: 2.0,
    start: pose({
      head: [103, 21],
      shoulder: [102, 33],
      hip: [100, 62],
      elbowF: [107, 48],
      handF: [108, 64],
      elbowB: [96, 48],
      handB: [96, 64],
      kneeF: [104, 86],
      ankleF: [100, 108],
      toeF: [109, 111],
      kneeB: [88, 88],
      ankleB: [79, 99],
      toeB: [77, 105],
    }),
    end: pose({
      head: [103, 10],
      shoulder: [102, 22],
      hip: [100, 51],
      elbowF: [107, 37],
      handF: [108, 53],
      elbowB: [96, 37],
      handB: [96, 53],
      kneeF: [104, 74],
      ankleF: [102, 95],
      toeF: [109, 111],
      kneeB: [88, 77],
      ankleB: [79, 88],
      toeB: [77, 94],
    }),
  },

  plank_tap: {
    prop: "mat",
    equip: "db_floor",
    highlight: ["torso", "armF"],
    arrow: [136, 98, 134, 76],
    dur: 2.2,
    start: pose({
      head: [144, 67],
      shoulder: [130, 74],
      elbowF: [132, 92],
      handF: [132, 110],
      elbowB: [126, 92],
      handB: [126, 110],
      hip: [86, 86],
      kneeF: [64, 96],
      ankleF: [42, 106],
      toeF: [44, 111],
      kneeB: [62, 97],
      ankleB: [40, 107],
      toeB: [42, 111],
    }),
    end: pose({
      head: [144, 67],
      shoulder: [130, 74],
      elbowF: [148, 87],
      handF: [130, 75],
      elbowB: [126, 92],
      handB: [126, 110],
      hip: [86, 86],
      kneeF: [64, 96],
      ankleF: [42, 106],
      toeF: [44, 111],
      kneeB: [62, 97],
      ankleB: [40, 107],
      toeB: [42, 111],
    }),
  },

  // --- MOBILITY FLOWS (15) ---

  couch_stretch: {
    prop: "wall_left",
    equip: "none",
    highlight: ["thighB", "hip"],
    arrow: [108, 66, 92, 52],
    dur: 3.4,
    start: pose({
      head: [118, 49],
      shoulder: [110, 61],
      elbowF: [118, 76],
      handF: [128, 84],
      elbowB: [104, 76],
      handB: [114, 84],
      hip: [92, 86],
      kneeF: [128, 86],
      ankleF: [130, 109],
      toeF: [139, 111],
      kneeB: [60, 107],
      ankleB: [44, 78],
      toeB: [43, 70],
    }),
    end: pose({
      head: [90, 38],
      shoulder: [88, 50],
      elbowF: [98, 64],
      handF: [104, 76],
      elbowB: [82, 64],
      handB: [88, 76],
      hip: [88, 85],
      kneeF: [128, 86],
      ankleF: [130, 109],
      toeF: [139, 111],
      kneeB: [60, 107],
      ankleB: [44, 78],
      toeB: [43, 70],
    }),
  },

  hip_90_90: {
    prop: "mat",
    equip: "none",
    highlight: ["hip", "thighF", "thighB"],
    arrow: [88, 78, 112, 78],
    dur: 3.0,
    start: pose({
      head: [96, 52],
      shoulder: [96, 65],
      elbowF: [82, 84],
      handF: [76, 106],
      elbowB: [110, 84],
      handB: [114, 106],
      hip: [96, 98],
      kneeF: [124, 95],
      ankleF: [140, 108],
      toeF: [146, 104],
      kneeB: [104, 82],
      ankleB: [80, 91],
      toeB: [76, 97],
    }),
    end: pose({
      head: [96, 52],
      shoulder: [96, 65],
      elbowF: [82, 84],
      handF: [76, 106],
      elbowB: [110, 84],
      handB: [114, 106],
      hip: [96, 98],
      kneeF: [68, 95],
      ankleF: [52, 108],
      toeF: [46, 104],
      kneeB: [88, 82],
      ankleB: [112, 91],
      toeB: [116, 97],
    }),
  },

  ankle_wall_mob: {
    prop: "wall_right",
    equip: "none",
    highlight: ["shinF", "ankleF"],
    arrow: [132, 80, 152, 80],
    dur: 2.6,
    start: pose({
      head: [96, 39],
      shoulder: [94, 51],
      elbowF: [124, 52],
      handF: [154, 52],
      elbowB: [120, 56],
      handB: [154, 56],
      hip: [90, 80],
      kneeF: [130, 84],
      ankleF: [130, 109],
      toeF: [140, 111],
      kneeB: [64, 108],
      ankleB: [42, 109],
      toeB: [38, 103],
    }),
    end: pose({
      head: [116, 42],
      shoulder: [114, 54],
      elbowF: [134, 54],
      handF: [154, 52],
      elbowB: [132, 56],
      handB: [154, 56],
      hip: [108, 84],
      kneeF: [152, 84],
      ankleF: [130, 109],
      toeF: [140, 111],
      kneeB: [64, 108],
      ankleB: [42, 109],
      toeB: [38, 103],
    }),
  },

  worlds_greatest: {
    prop: "mat",
    equip: "none",
    highlight: ["torso", "hip", "armF"],
    arrow: [120, 96, 126, 40],
    dur: 3.4,
    start: pose({
      head: [134, 70],
      shoulder: [122, 77],
      elbowF: [120, 95],
      handF: [118, 104],
      elbowB: [126, 94],
      handB: [128, 110],
      hip: [94, 86],
      kneeF: [132, 86],
      ankleF: [132, 109],
      toeF: [141, 111],
      kneeB: [72, 95],
      ankleB: [44, 107],
      toeB: [46, 111],
    }),
    end: pose({
      head: [130, 62],
      shoulder: [122, 74],
      elbowF: [123, 53],
      handF: [124, 34],
      elbowB: [126, 92],
      handB: [128, 110],
      hip: [94, 86],
      kneeF: [132, 86],
      ankleF: [132, 109],
      toeF: [141, 111],
      kneeB: [72, 95],
      ankleB: [44, 107],
      toeB: [46, 111],
    }),
  },

  pigeon_hold: {
    prop: "mat",
    equip: "none",
    highlight: ["hip", "thighF"],
    arrow: [110, 64, 134, 84],
    dur: 3.8,
    start: pose({
      head: [108, 56],
      shoulder: [104, 70],
      elbowF: [112, 90],
      handF: [118, 109],
      elbowB: [98, 90],
      handB: [102, 109],
      hip: [94, 100],
      kneeF: [124, 106],
      ankleF: [108, 109],
      toeF: [102, 109],
      kneeB: [64, 106],
      ankleB: [36, 109],
      toeB: [30, 105],
    }),
    end: pose({
      head: [138, 84],
      shoulder: [124, 88],
      elbowF: [134, 107],
      handF: [152, 108],
      elbowB: [130, 107],
      handB: [148, 108],
      hip: [94, 100],
      kneeF: [124, 106],
      ankleF: [108, 109],
      toeF: [102, 109],
      kneeB: [64, 106],
      ankleB: [36, 109],
      toeB: [30, 105],
    }),
  },

  hamstring_floss: {
    prop: "mat",
    equip: "none",
    highlight: ["thighF", "shinF"],
    arrow: [130, 70, 110, 42],
    dur: 2.6,
    start: pose({
      head: [42, 102],
      shoulder: [58, 105],
      elbowF: [82, 94],
      handF: [103, 84],
      elbowB: [80, 96],
      handB: [101, 86],
      hip: [104, 106],
      kneeF: [104, 75],
      ankleF: [132, 77],
      toeF: [136, 70],
      kneeB: [136, 108],
      ankleB: [168, 109],
      toeB: [171, 102],
    }),
    end: pose({
      head: [42, 102],
      shoulder: [58, 105],
      elbowF: [82, 94],
      handF: [103, 84],
      elbowB: [80, 96],
      handB: [101, 86],
      hip: [104, 106],
      kneeF: [105, 74],
      ankleF: [107, 42],
      toeF: [116, 40],
      kneeB: [136, 108],
      ankleB: [168, 109],
      toeB: [171, 102],
    }),
  },

  thoracic_book: {
    prop: "mat",
    equip: "none",
    highlight: ["torso", "armF"],
    arrow: [122, 82, 60, 68],
    dur: 3.4,
    start: pose({
      head: [58, 90],
      shoulder: [72, 92],
      elbowF: [102, 94],
      handF: [132, 96],
      elbowB: [102, 98],
      handB: [132, 98],
      hip: [98, 100],
      kneeF: [126, 95],
      ankleF: [112, 109],
      toeF: [106, 109],
      kneeB: [130, 104],
      ankleB: [162, 108],
      toeB: [166, 102],
    }),
    end: pose({
      head: [56, 89],
      shoulder: [72, 92],
      elbowF: [56, 74],
      handF: [36, 84],
      elbowB: [102, 98],
      handB: [132, 98],
      hip: [98, 100],
      kneeF: [126, 95],
      ankleF: [112, 109],
      toeF: [106, 109],
      kneeB: [130, 104],
      ankleB: [162, 108],
      toeB: [166, 102],
    }),
  },

  adductor_rock: {
    prop: "mat",
    equip: "none",
    highlight: ["thighF", "hip"],
    arrow: [94, 76, 66, 84],
    dur: 2.8,
    start: pose({
      head: [134, 66],
      shoulder: [122, 74],
      elbowF: [122, 92],
      handF: [122, 109],
      elbowB: [116, 92],
      handB: [116, 109],
      hip: [90, 82],
      kneeF: [114, 98],
      ankleF: [144, 109],
      toeF: [152, 110],
      kneeB: [74, 108],
      ankleB: [48, 109],
      toeB: [43, 104],
    }),
    end: pose({
      head: [114, 72],
      shoulder: [102, 80],
      elbowF: [112, 95],
      handF: [122, 109],
      elbowB: [106, 95],
      handB: [116, 109],
      hip: [62, 88],
      kneeF: [102, 100],
      ankleF: [144, 109],
      toeF: [152, 110],
      kneeB: [74, 108],
      ankleB: [48, 109],
      toeB: [43, 104],
    }),
  },

  deep_squat_pry: {
    prop: "none",
    equip: "db_goblet",
    highlight: ["hip", "thighF"],
    arrow: [82, 82, 82, 98],
    dur: 3.0,
    start: pose({
      head: [106, 48],
      shoulder: [98, 60],
      hip: [82, 84],
      elbowF: [112, 74],
      handF: [118, 64],
      elbowB: [108, 74],
      handB: [114, 64],
      kneeF: [120, 84],
      ankleF: [104, 109],
      toeF: [114, 111],
      kneeB: [115, 84],
      ankleB: [100, 109],
      toeB: [110, 111],
    }),
    end: pose({
      head: [104, 54],
      shoulder: [96, 65],
      hip: [78, 94],
      elbowF: [115, 84],
      handF: [120, 74],
      elbowB: [111, 84],
      handB: [116, 74],
      kneeF: [124, 88],
      ankleF: [104, 109],
      toeF: [114, 111],
      kneeB: [119, 88],
      ankleB: [100, 109],
      toeB: [110, 111],
    }),
  },

  calf_wall_stretch: {
    prop: "wall_right",
    equip: "none",
    highlight: ["shinB", "ankleB"],
    arrow: [74, 84, 88, 94],
    dur: 3.4,
    start: pose({
      head: [122, 32],
      shoulder: [116, 44],
      elbowF: [136, 46],
      handF: [154, 48],
      elbowB: [134, 50],
      handB: [154, 52],
      hip: [92, 66],
      kneeF: [122, 78],
      ankleF: [120, 109],
      toeF: [129, 111],
      kneeB: [72, 87],
      ankleB: [52, 109],
      toeB: [62, 111],
    }),
    end: pose({
      head: [125, 36],
      shoulder: [120, 48],
      elbowF: [138, 48],
      handF: [154, 48],
      elbowB: [136, 52],
      handB: [154, 52],
      hip: [96, 70],
      kneeF: [126, 80],
      ankleF: [120, 109],
      toeF: [129, 111],
      kneeB: [82, 92],
      ankleB: [52, 109],
      toeB: [62, 111],
    }),
  },

  cat_cow_wave: {
    prop: "mat",
    equip: "none",
    highlight: ["torso"],
    arrow: [98, 62, 98, 90],
    dur: 3.4,
    start: pose({
      head: [136, 84],
      shoulder: [122, 74],
      spineBend: [96, 56],
      elbowF: [126, 92],
      handF: [128, 109],
      elbowB: [122, 92],
      handB: [124, 109],
      hip: [72, 78],
      kneeF: [72, 108],
      ankleF: [46, 109],
      toeF: [40, 104],
      kneeB: [68, 108],
      ankleB: [42, 109],
      toeB: [36, 104],
    }),
    end: pose({
      head: [138, 68],
      shoulder: [122, 80],
      spineBend: [96, 96],
      elbowF: [126, 95],
      handF: [128, 109],
      elbowB: [122, 95],
      handB: [124, 109],
      hip: [72, 80],
      kneeF: [72, 108],
      ankleF: [46, 109],
      toeF: [40, 104],
      kneeB: [68, 108],
      ankleB: [42, 109],
      toeB: [36, 104],
    }),
  },

  childs_reach: {
    prop: "mat",
    equip: "none",
    highlight: ["torso", "armF"],
    arrow: [134, 98, 166, 98],
    dur: 3.6,
    start: pose({
      head: [112, 98],
      shoulder: [100, 94],
      elbowF: [120, 101],
      handF: [138, 108],
      elbowB: [118, 103],
      handB: [134, 108],
      hip: [56, 92],
      kneeF: [78, 108],
      ankleF: [48, 109],
      toeF: [42, 105],
      kneeB: [76, 108],
      ankleB: [46, 109],
      toeB: [40, 105],
    }),
    end: pose({
      head: [114, 100],
      shoulder: [102, 96],
      elbowF: [134, 102],
      handF: [164, 108],
      elbowB: [128, 103],
      handB: [152, 108],
      hip: [56, 92],
      kneeF: [78, 108],
      ankleF: [48, 109],
      toeF: [42, 105],
      kneeB: [76, 108],
      ankleB: [46, 109],
      toeB: [40, 105],
    }),
  },

  figure_four: {
    prop: "mat",
    equip: "none",
    highlight: ["hip", "thighF"],
    arrow: [130, 88, 110, 74],
    dur: 3.4,
    start: pose({
      head: [42, 102],
      shoulder: [58, 105],
      elbowF: [72, 108],
      handF: [88, 108],
      elbowB: [70, 108],
      handB: [84, 108],
      hip: [104, 106],
      kneeF: [116, 92],
      ankleF: [130, 80],
      toeF: [135, 74],
      kneeB: [130, 80],
      ankleB: [144, 109],
      toeB: [152, 110],
    }),
    end: pose({
      head: [42, 102],
      shoulder: [58, 105],
      elbowF: [84, 93],
      handF: [108, 84],
      elbowB: [82, 95],
      handB: [106, 86],
      hip: [104, 106],
      kneeF: [100, 82],
      ankleF: [114, 71],
      toeF: [120, 66],
      kneeB: [114, 71],
      ankleB: [128, 93],
      toeB: [134, 88],
    }),
  },

  calf_flush: {
    prop: "mat",
    equip: "none",
    highlight: ["shinF", "shinB"],
    arrow: [46, 94, 46, 110],
    dur: 2.4,
    start: pose({
      head: [106, 83],
      shoulder: [114, 75],
      elbowF: [126, 92],
      handF: [136, 109],
      elbowB: [122, 92],
      handB: [132, 109],
      hip: [82, 46],
      kneeF: [64, 78],
      ankleF: [46, 109],
      toeF: [55, 111],
      kneeB: [70, 74],
      ankleB: [48, 96],
      toeB: [56, 108],
    }),
    end: pose({
      head: [106, 83],
      shoulder: [114, 75],
      elbowF: [126, 92],
      handF: [136, 109],
      elbowB: [122, 92],
      handB: [132, 109],
      hip: [82, 46],
      kneeF: [70, 74],
      ankleF: [48, 96],
      toeF: [56, 108],
      kneeB: [64, 78],
      ankleB: [46, 109],
      toeB: [55, 111],
    }),
  },

  legs_up_wall: {
    prop: "wall_right",
    equip: "none",
    highlight: ["thighF", "shinF"],
    arrow: [132, 40, 132, 24],
    dur: 4.0,
    start: pose({
      head: [48, 102],
      shoulder: [66, 105],
      elbowF: [72, 109],
      handF: [88, 109],
      elbowB: [68, 109],
      handB: [84, 109],
      hip: [136, 105],
      kneeF: [145, 67],
      ankleF: [150, 29],
      toeF: [142, 24],
      kneeB: [143, 67],
      ankleB: [148, 29],
      toeB: [140, 24],
    }),
    end: pose({
      head: [48, 102],
      shoulder: [66, 101],
      elbowF: [72, 109],
      handF: [88, 109],
      elbowB: [68, 109],
      handB: [84, 109],
      hip: [136, 105],
      kneeF: [145, 67],
      ankleF: [150, 27],
      toeF: [140, 29],
      kneeB: [143, 67],
      ankleB: [148, 27],
      toeB: [138, 29],
    }),
  },
};

export function hasExerciseDiagram(exerciseId) {
  return Boolean(EXERCISE_DIAGRAMS[exerciseId]);
}

function animTag(attr, sVal, eVal, dur, animateOn) {
  if (!animateOn || sVal === eVal) return "";
  return `<animate attributeName="${attr}" values="${sVal};${eVal};${sVal}" dur="${dur}s" repeatCount="indefinite" calcMode="spline" keySplines="0.42 0 0.58 1;0.42 0 0.58 1" />`;
}

function drawLimb(sA, sB, eA, eB, { stroke, width, dur, animateOn, opacity = 1, cap = "round" }) {
  return `
    <line x1="${sA[0]}" y1="${sA[1]}" x2="${sB[0]}" y2="${sB[1]}" stroke="${stroke}" stroke-width="${width}" stroke-linecap="${cap}" opacity="${opacity}">
      ${animTag("x1", sA[0], eA[0], dur, animateOn)}
      ${animTag("y1", sA[1], eA[1], dur, animateOn)}
      ${animTag("x2", sB[0], eB[0], dur, animateOn)}
      ${animTag("y2", sB[1], eB[1], dur, animateOn)}
    </line>
  `;
}

function drawProp(propType) {
  const propFill = "var(--diagram-prop, rgba(148,163,184,0.28))";
  const propStroke = "rgba(148,163,184,0.45)";
  const ground = `<line x1="12" y1="112" x2="188" y2="112" stroke="${propStroke}" stroke-width="1.5" />`;
  if (propType === "bench_back") {
    return `${ground}<rect x="26" y="88" width="32" height="24" rx="4" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />`;
  }
  if (propType === "bench_hip") {
    return `${ground}<rect x="26" y="86" width="44" height="26" rx="4" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />`;
  }
  if (propType === "bench_right") {
    return `${ground}<rect x="136" y="88" width="38" height="24" rx="4" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />`;
  }
  if (propType === "step_center") {
    return `${ground}<rect x="78" y="96" width="40" height="16" rx="3" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />`;
  }
  if (propType === "step_front") {
    return `${ground}<rect x="108" y="86" width="42" height="26" rx="4" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />`;
  }
  if (propType === "chair") {
    return `${ground}
      <rect x="40" y="79" width="38" height="33" rx="4" fill="${propFill}" stroke="${propStroke}" stroke-width="1.2" />
      <rect x="40" y="42" width="8" height="39" rx="3" fill="${propFill}" />
      <rect x="100" y="102" width="24" height="10" rx="2" fill="${propFill}" stroke="${propStroke}" stroke-width="1" />`;
  }
  if (propType === "wall_left") {
    return `${ground}<rect x="30" y="14" width="12" height="98" rx="3" fill="${propFill}" stroke="${propStroke}" stroke-width="1" />`;
  }
  if (propType === "wall_right") {
    return `${ground}<rect x="156" y="14" width="12" height="98" rx="3" fill="${propFill}" stroke="${propStroke}" stroke-width="1" />`;
  }
  if (propType === "mat") {
    return `${ground}<rect x="22" y="109" width="156" height="4" rx="2" fill="rgba(16,185,129,0.22)" />`;
  }
  return ground;
}

function drawEquipment(equipType, equipmentMode, s, e, dur, animateOn) {
  if (!equipType || equipType === "none" || equipmentMode === "bodyweight") return "";
  const eqColor = "#6366F1";

  if (equipType === "db_hands" || equipType === "db_floor" || equipType === "db_overhead") {
    return `
      <circle cx="${s.handF[0]}" cy="${s.handF[1] + 2}" r="4.5" fill="${eqColor}" opacity="0.92">
        ${animTag("cx", s.handF[0], e.handF[0], dur, animateOn)}
        ${animTag("cy", s.handF[1] + 2, e.handF[1] + 2, dur, animateOn)}
      </circle>
    `;
  }
  if (equipType === "db_goblet") {
    if (equipmentMode === "gym") {
      return `
        <circle cx="${s.shoulder[0]}" cy="${s.shoulder[1] - 3}" r="6" fill="${eqColor}" opacity="0.9">
          ${animTag("cx", s.shoulder[0], e.shoulder[0], dur, animateOn)}
          ${animTag("cy", s.shoulder[1] - 3, e.shoulder[1] - 3, dur, animateOn)}
        </circle>
      `;
    }
    return `
      <rect x="${s.handF[0] - 4}" y="${s.handF[1] - 5}" width="8" height="10" rx="2" fill="${eqColor}" opacity="0.92">
        ${animTag("x", s.handF[0] - 4, e.handF[0] - 4, dur, animateOn)}
        ${animTag("y", s.handF[1] - 5, e.handF[1] - 5, dur, animateOn)}
      </rect>
    `;
  }
  if (equipType === "db_knee") {
    return `
      <rect x="${s.kneeF[0] - 5}" y="${s.kneeF[1] - 11}" width="10" height="8" rx="2" fill="${eqColor}" opacity="0.92">
        ${animTag("x", s.kneeF[0] - 5, e.kneeF[0] - 5, dur, animateOn)}
        ${animTag("y", s.kneeF[1] - 11, e.kneeF[1] - 11, dur, animateOn)}
      </rect>
    `;
  }
  if (equipType === "barbell_hip") {
    const r = equipmentMode === "gym" ? 7 : 4.8;
    return `
      <circle cx="${s.hip[0]}" cy="${s.hip[1] - 3}" r="${r}" fill="${eqColor}" opacity="0.92">
        ${animTag("cx", s.hip[0], e.hip[0], dur, animateOn)}
        ${animTag("cy", s.hip[1] - 3, e.hip[1] - 3, dur, animateOn)}
      </circle>
    `;
  }
  if (equipType === "band_legs") {
    return `
      <line x1="${s.kneeF[0]}" y1="${s.kneeF[1]}" x2="${s.kneeB[0]}" y2="${s.kneeB[1]}" stroke="${eqColor}" stroke-width="2.2" stroke-dasharray="3 2">
        ${animTag("x1", s.kneeF[0], e.kneeF[0], dur, animateOn)}
        ${animTag("y1", s.kneeF[1], e.kneeF[1], dur, animateOn)}
        ${animTag("x2", s.kneeB[0], e.kneeB[0], dur, animateOn)}
        ${animTag("y2", s.kneeB[1], e.kneeB[1], dur, animateOn)}
      </line>
    `;
  }
  if (equipType === "ball_feet") {
    return `
      <circle cx="${s.ankleF[0]}" cy="${s.ankleF[1] + 5}" r="11" fill="rgba(99,102,241,0.22)" stroke="${eqColor}" stroke-width="1.5">
        ${animTag("cx", s.ankleF[0], e.ankleF[0], dur, animateOn)}
        ${animTag("cy", s.ankleF[1] + 5, e.ankleF[1] + 5, dur, animateOn)}
      </circle>
    `;
  }
  return "";
}

function drawHighlightLayer(highlightKeys, s, e, dur, animateOn) {
  if (!Array.isArray(highlightKeys) || !highlightKeys.length) return "";
  const glow = "rgba(16, 185, 129, 0.36)";
  const parts = [];
  for (const key of highlightKeys) {
    if (key === "thighF") parts.push(drawLimb(s.hip, s.kneeF, e.hip, e.kneeF, { stroke: glow, width: 12, dur, animateOn }));
    else if (key === "thighB") parts.push(drawLimb(s.hip, s.kneeB, e.hip, e.kneeB, { stroke: glow, width: 12, dur, animateOn }));
    else if (key === "shinF") parts.push(drawLimb(s.kneeF, s.ankleF, e.kneeF, e.ankleF, { stroke: glow, width: 10, dur, animateOn }));
    else if (key === "shinB") parts.push(drawLimb(s.kneeB, s.ankleB, e.kneeB, e.ankleB, { stroke: glow, width: 10, dur, animateOn }));
    else if (key === "torso") parts.push(drawLimb(s.hip, s.shoulder, e.hip, e.shoulder, { stroke: glow, width: 13, dur, animateOn }));
    else if (key === "armF") parts.push(drawLimb(s.shoulder, s.elbowF, e.shoulder, e.elbowF, { stroke: glow, width: 10, dur, animateOn }));
    else if (key === "hip") {
      parts.push(`
        <circle cx="${s.hip[0]}" cy="${s.hip[1]}" r="9" fill="${glow}">
          ${animTag("cx", s.hip[0], e.hip[0], dur, animateOn)}
          ${animTag("cy", s.hip[1], e.hip[1], dur, animateOn)}
        </circle>
      `);
    } else if (key === "ankleF") {
      parts.push(`
        <circle cx="${s.ankleF[0]}" cy="${s.ankleF[1]}" r="7" fill="${glow}">
          ${animTag("cx", s.ankleF[0], e.ankleF[0], dur, animateOn)}
          ${animTag("cy", s.ankleF[1], e.ankleF[1], dur, animateOn)}
        </circle>
      `);
    }
  }
  return parts.join("");
}

export function renderExerciseDiagramSVG(
  exerciseId,
  { equipmentMode = "dumbbells", mode = "animate", compact = false } = {}
) {
  const def = EXERCISE_DIAGRAMS[exerciseId];
  const fg = "var(--diagram-fg, #E2E8F0)";
  const back = "var(--diagram-back, #64748B)";

  if (!def) {
    return `<svg viewBox="0 0 200 130" style="width:100%;height:100%;display:block;background:var(--diagram-bg,rgba(11,14,20,0.65));border-radius:10px;"><line x1="12" y1="112" x2="188" y2="112" stroke="${back}" stroke-width="1.5" /><circle cx="100" cy="52" r="14" fill="none" stroke="#10B981" stroke-width="2.5" /><text x="100" y="84" text-anchor="middle" fill="${back}" font-size="11">Runner Form</text></svg>`;
  }

  const animateOn = mode === "animate";
  const s = mode === "end" ? def.end : def.start;
  const e = animateOn ? def.end : s;
  const dur = def.dur || 2.5;

  const torsoHtml = s.spineBend
    ? (() => {
        const dStart = `M ${s.hip[0]} ${s.hip[1]} Q ${s.spineBend[0]} ${s.spineBend[1]} ${s.shoulder[0]} ${s.shoulder[1]}`;
        const dEnd = `M ${e.hip[0]} ${e.hip[1]} Q ${(e.spineBend || s.spineBend)[0]} ${(e.spineBend || s.spineBend)[1]} ${e.shoulder[0]} ${e.shoulder[1]}`;
        return `<path d="${dStart}" fill="none" stroke="${fg}" stroke-width="6.5" stroke-linecap="round">${animateOn ? `<animate attributeName="d" values="${dStart};${dEnd};${dStart}" dur="${dur}s" repeatCount="indefinite" calcMode="spline" keySplines="0.42 0 0.58 1;0.42 0 0.58 1" />` : ""}</path>`;
      })()
    : drawLimb(s.hip, s.shoulder, e.hip, e.shoulder, { stroke: fg, width: 6.5, dur, animateOn });

  const arrowHtml =
    !compact && def.arrow
      ? `<line x1="${def.arrow[0]}" y1="${def.arrow[1]}" x2="${def.arrow[2]}" y2="${def.arrow[3]}" stroke="#F59E0B" stroke-width="1.8" stroke-dasharray="3 2.5" opacity="0.85" /><circle cx="${def.arrow[2]}" cy="${def.arrow[3]}" r="2.6" fill="#F59E0B" opacity="0.9" />`
      : "";

  const badgeHtml =
    !compact && mode !== "animate"
      ? `<text x="190" y="16" text-anchor="end" fill="#94A3B8" font-size="9" font-weight="700">${mode === "start" ? "START" : "PEAK"}</text>`
      : "";

  return `
    <svg viewBox="0 0 200 130" style="width:100%;height:100%;display:block;background:var(--diagram-bg,rgba(11,14,20,0.65));border-radius:10px;">
      ${drawProp(def.prop)}
      ${drawLimb(s.shoulder, s.elbowB, e.shoulder, e.elbowB, { stroke: back, width: 4, dur, animateOn, opacity: 0.72 })}
      ${drawLimb(s.elbowB, s.handB, e.elbowB, e.handB, { stroke: back, width: 3.6, dur, animateOn, opacity: 0.72 })}
      ${drawLimb(s.hip, s.kneeB, e.hip, e.kneeB, { stroke: back, width: 5, dur, animateOn, opacity: 0.72 })}
      ${drawLimb(s.kneeB, s.ankleB, e.kneeB, e.ankleB, { stroke: back, width: 4.2, dur, animateOn, opacity: 0.72 })}
      ${drawLimb(s.ankleB, s.toeB, e.ankleB, e.toeB, { stroke: back, width: 3.8, dur, animateOn, opacity: 0.72 })}
      ${drawHighlightLayer(def.highlight, s, e, dur, animateOn)}
      ${torsoHtml}
      <circle cx="${s.head[0]}" cy="${s.head[1]}" r="7.2" fill="${fg}">
        ${animTag("cx", s.head[0], e.head[0], dur, animateOn)}
        ${animTag("cy", s.head[1], e.head[1], dur, animateOn)}
      </circle>
      ${drawLimb(s.hip, s.kneeF, e.hip, e.kneeF, { stroke: fg, width: 5.5, dur, animateOn })}
      ${drawLimb(s.kneeF, s.ankleF, e.kneeF, e.ankleF, { stroke: fg, width: 4.5, dur, animateOn })}
      ${drawLimb(s.ankleF, s.toeF, e.ankleF, e.toeF, { stroke: fg, width: 4, dur, animateOn })}
      ${drawLimb(s.shoulder, s.elbowF, e.shoulder, e.elbowF, { stroke: fg, width: 4.2, dur, animateOn })}
      ${drawLimb(s.elbowF, s.handF, e.elbowF, e.handF, { stroke: fg, width: 3.8, dur, animateOn })}
      <circle cx="${s.hip[0]}" cy="${s.hip[1]}" r="3" fill="#10B981">
        ${animTag("cx", s.hip[0], e.hip[0], dur, animateOn)}
        ${animTag("cy", s.hip[1], e.hip[1], dur, animateOn)}
      </circle>
      <circle cx="${s.kneeF[0]}" cy="${s.kneeF[1]}" r="2.5" fill="#10B981">
        ${animTag("cx", s.kneeF[0], e.kneeF[0], dur, animateOn)}
        ${animTag("cy", s.kneeF[1], e.kneeF[1], dur, animateOn)}
      </circle>
      ${drawEquipment(def.equip, equipmentMode, s, e, dur, animateOn)}
      ${arrowHtml}
      ${badgeHtml}
    </svg>
  `;
}
