import { useState } from "react";
import { AREAS, SKILLS, WAGES_VALID, WORK_TYPES, comparePay, hasSkillGrades, rupees } from "./minWages.js";

// Local date as YYYY-MM-DD, compared as text with the end of the rates' validity.
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** 💰 Compare your pay with the central government minimum wage. */
export default function WageCheck({ t, onAsk }) {
  const [work, setWork] = useState("construction");
  const [skill, setSkill] = useState("unskilled");
  const [area, setArea] = useState("C");
  const [pay, setPay] = useState("");
  const [per, setPer] = useState("day");
  const [result, setResult] = useState(null);

  const amount = Number(pay);
  const valid = pay !== "" && Number.isFinite(amount) && amount > 0;

  function check(e) {
    e.preventDefault();
    if (!valid) return;
    setResult(comparePay({ work, skill, area, pay: amount, per }));
  }

  const reset = (setter) => (e) => {
    setter(e.target.value);
    setResult(null);
  };

  function askWhatToDo() {
    const question = t.wageQuestion
      .replace("{work}", t.work[work])
      .replace("{pay}", result.payDay.toLocaleString("en-IN"))
      .replace("{min}", result.minDay.toLocaleString("en-IN"));
    onAsk(question);
  }

  return (
    <form className="card wage" onSubmit={check}>
      <h2>💰 {t.wageTitle}</h2>
      <p className="muted">{t.wageIntro}</p>

      <div className="wage-grid">
        <label>
          <span>{t.wageWork}</span>
          <select value={work} onChange={reset(setWork)}>
            {WORK_TYPES.map((w) => (
              <option key={w} value={w}>
                {t.work[w]}
              </option>
            ))}
          </select>
        </label>

        {hasSkillGrades(work) && (
          <label>
            <span>{t.wageSkill}</span>
            <select value={skill} onChange={reset(setSkill)}>
              {SKILLS.map((s) => (
                <option key={s} value={s}>
                  {t.skill[s]}
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="full">
          <span>{t.wageArea}</span>
          <select value={area} onChange={reset(setArea)}>
            {AREAS.map((a) => (
              <option key={a} value={a}>
                {t.area[a]}
              </option>
            ))}
          </select>
        </label>

        <div className="full pay-row">
          <label>
            <span>{t.wagePay}</span>
            <input
              type="number"
              inputMode="numeric"
              min="1"
              value={pay}
              onChange={reset(setPay)}
              placeholder={per === "day" ? "500" : "12000"}
            />
          </label>
          <label>
            <span>&nbsp;</span>
            <select value={per} onChange={reset(setPer)} aria-label={t.wagePay}>
              <option value="day">{t.per.day}</option>
              <option value="month">{t.per.month}</option>
            </select>
          </label>
        </div>
      </div>

      <div className="actions">
        <button type="submit" className="primary" disabled={!valid}>
          {t.wageCheck}
        </button>
      </div>

      {result && (
        <div className={`wage-result ${result.below ? "below" : "ok"}`} role="status">
          <p>
            <strong>{t.wageMin}:</strong> {rupees(result.minDay)} {t.perDay} · {rupees(result.minMonth)} {t.perMonth}
          </p>
          <p className="verdict">
            {result.below ? `⚠️ ${t.wageBelow.replace("{gap}", result.gapMonth.toLocaleString("en-IN"))}` : `✅ ${t.wageOk}`}
          </p>
          {result.below && (
            <button type="button" className="link" onClick={askWhatToDo}>
              {t.wageAsk} →
            </button>
          )}
        </div>
      )}
      {today() > WAGES_VALID.to && <p className="small warn">{t.wageOutdated}</p>}
      <p className="muted small">{t.wageNote}</p>
    </form>
  );
}
