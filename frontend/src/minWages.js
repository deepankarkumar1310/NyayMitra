// Central Sphere minimum wages (basic + VDA), rupees per day.
// Source: Labour Bureau VDA order, File No. 6/1/2026-VDA dated 30 Sep 2026,
// effective 1 Oct 2026 - 31 Mar 2027. Revised every April and October:
// update RATES and the dates below (and the wageNote strings in i18n.js).
//
// Area A: Ahmedabad, Bengaluru, Chennai, Delhi, Faridabad Complex, Ghaziabad,
// Greater Mumbai, Gurgaon, Hyderabad, Kanpur, Kolkata, Lucknow, Nagpur,
// Navi Mumbai, Noida, Pune, Secunderabad. Area B: other large cities listed in
// the order (e.g. Jaipur, Patna, Bhopal, Indore, Surat, Coimbatore).
// Area C: everywhere else.

export const WAGES_VALID = { from: "2026-10-01", to: "2027-03-31" };
export const DAYS_PER_MONTH = 26;

export const SKILLS = ["unskilled", "semi", "skilled", "high"];
export const AREAS = ["A", "B", "C"];

// For work types without skill grades the same rate applies to everyone ("any").
export const RATES = {
  construction: {
    unskilled: { A: 840, B: 704, C: 565 },
    semi: { A: 933, B: 794, C: 661 },
    skilled: { A: 1024, B: 933, C: 794 },
    high: { A: 1111, B: 1024, C: 933 },
  },
  cleaning: { any: { A: 840, B: 704, C: 565 } },
  loading: { any: { A: 840, B: 704, C: 565 } },
  guard: { any: { A: 1024, B: 933, C: 794 } },
  guardArmed: { any: { A: 1111, B: 1024, C: 933 } },
  agriculture: {
    unskilled: { A: 537, B: 491, C: 486 },
    semi: { A: 587, B: 539, C: 496 },
    skilled: { A: 637, B: 587, C: 538 },
    high: { A: 705, B: 655, C: 587 },
  },
};

export const WORK_TYPES = Object.keys(RATES);

export const hasSkillGrades = (work) => !RATES[work].any;

/** Legal minimum per day for the chosen work, skill and area. */
export function minimumPerDay(work, skill, area) {
  const table = RATES[work];
  return (table.any || table[skill])[area];
}

/** Compare a worker's pay with the minimum. `per` is "day" or "month". */
export function comparePay({ work, skill, area, pay, per }) {
  const minDay = minimumPerDay(work, skill, area);
  const minMonth = minDay * DAYS_PER_MONTH;
  const payDay = per === "month" ? pay / DAYS_PER_MONTH : pay;
  const payMonth = per === "month" ? pay : pay * DAYS_PER_MONTH;
  return {
    minDay,
    minMonth,
    payDay: Math.round(payDay),
    below: payMonth < minMonth,
    gapMonth: Math.max(0, Math.round(minMonth - payMonth)),
  };
}

export const rupees = (n) => `₹${Math.round(n).toLocaleString("en-IN")}`;
