/**
 * todoist-fast-card
 *
 * Renders one or more Todoist projects (todo entities) with a single shared
 * add-task row. All speed comes from the todoist_fast integration's entity
 * state being optimistic — this card is a plain state-driven renderer that
 * calls stock todo.* services. It never talks to Todoist directly, so no
 * API token ever reaches the browser.
 *
 * Not supported: labels, sections, priority. Home Assistant's `todo` entity
 * model (TodoItem: uid/summary/status/due/description) has no fields for
 * them — surfacing them would mean this card bypassing the entity and
 * calling Todoist's API directly with the token embedded client-side,
 * which this project deliberately avoids.
 *
 * Config:
 *   type: custom:todoist-fast-card
 *   title: Todoist - Adam            # optional card-level heading
 *   accent_color: '#b5482f'          # optional, default terracotta
 *   projects:                        # 1 entry = single-project card,
 *     - entity: todo.me_2            # multiple = one card, one section
 *       name: Me                     # each, sharing one add-task row
 *     - entity: todo.coach_2
 *       name: Coach
 *   due_date_filter: all             # all | has_due | no_due (default: all)
 *   due_window_start_days: -3        # optional; relative to today, inclusive
 *   due_window_end_days: 7           # optional; relative to today, inclusive
 *   hide_empty_projects: true        # default: true
 *   sort_by_due_date: false          # default: false (Todoist's own order)
 *   show_completed: true             # default: true; false hides completed
 *                                     # tasks entirely (no "show N completed"
 *                                     # toggle at all)
 *   show_completed_limit: null       # default: null (no cap when expanded)
 *   show_add: true                   # default: true
 *   show_delete: true                # default: true
 *   show_description: false          # default: false
 *   show_dates: true                 # default: true (due-date badges)
 *   click_to_reschedule: true        # default: true; clicking a task row
 *                                     # opens a native date picker to set its
 *                                     # due date. Ignored (tap_action/
 *                                     # hold_action win) once either is set.
 *   tap_action: { action: none }     # action on a task row's text
 *   hold_action: { action: none }    # long-press action on a task row's text
 */
const esc = (value) =>
  String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

const dayKey = (d) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d, n) => {
  const copy = new Date(d);
  copy.setDate(copy.getDate() + n);
  return copy;
};

// Buckets a task's due date against "today" in the browser's local time.
// item.due (from the todo/item/list websocket call) is a plain YYYY-MM-DD
// or an ISO datetime string; both parse fine via `new Date(...)`.
const dueBucket = (due) => {
  if (!due) return "none";
  const dueDate = new Date(due);
  if (Number.isNaN(dueDate.getTime())) return "none";
  const today = new Date();
  if (dayKey(dueDate) === dayKey(today)) return "today";
  return dueDate < startOfDay(today) ? "overdue" : "future";
};

const dueLabel = (due, bucket) => {
  if (bucket === "none") return "";
  if (bucket === "today") return "Today";
  const dueDate = new Date(due);
  if (bucket === "overdue") {
    const days = Math.round((startOfDay(new Date()) - dueDate) / 86400000);
    return days === 1 ? "Yesterday" : `${days}d overdue`;
  }
  return dueDate.toLocaleDateString(undefined, { month: "short", day: "numeric" });
};

const WEEKDAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

// Lightweight quick-add parser. Recognizes a trailing/leading "#ProjectName"
// (matched against this card's configured project names, not Todoist
// sections/labels) and a trailing "@<date phrase>" (today, tomorrow, a
// weekday name, or M/D). Anything unrecognized is left in the summary
// untouched — this never fails, it just parses less.
function parseQuickAdd(text, projects) {
  let summary = text;
  let entity = null;
  let due = null;

  const hashMatch = summary.match(/(?:^|\s)#(\S+)/);
  if (hashMatch) {
    const name = hashMatch[1].toLowerCase();
    const match = projects.find((p) => (p.name || p.entity).toLowerCase() === name);
    if (match) {
      entity = match.entity;
      summary = (summary.slice(0, hashMatch.index) + summary.slice(hashMatch.index + hashMatch[0].length)).trim();
    }
  }

  const atMatch = summary.match(/(?:^|\s)@(\S+)/);
  if (atMatch) {
    const phrase = atMatch[1].toLowerCase();
    const today = startOfDay(new Date());
    let parsed = null;
    if (phrase === "today") {
      parsed = today;
    } else if (phrase === "tomorrow" || phrase === "tmrw") {
      parsed = addDays(today, 1);
    } else if (WEEKDAYS.includes(phrase.slice(0, 3))) {
      const target = WEEKDAYS.indexOf(phrase.slice(0, 3));
      let delta = (target - today.getDay() + 7) % 7;
      if (delta === 0) delta = 7;
      parsed = addDays(today, delta);
    } else if (/^\d{1,2}\/\d{1,2}$/.test(phrase)) {
      const [m, d] = phrase.split("/").map(Number);
      const candidate = new Date(today.getFullYear(), m - 1, d);
      parsed = candidate < today ? new Date(today.getFullYear() + 1, m - 1, d) : candidate;
    }
    if (parsed) {
      due = `${parsed.getFullYear()}-${String(parsed.getMonth() + 1).padStart(2, "0")}-${String(
        parsed.getDate()
      ).padStart(2, "0")}`;
      summary = (summary.slice(0, atMatch.index) + summary.slice(atMatch.index + atMatch[0].length)).trim();
    }
  }

  return { summary: summary.trim(), entity, due };
}

class TodoistFastCard extends HTMLElement {
  setConfig(config) {
    const projects = config.projects || (config.entity ? [{ entity: config.entity, name: config.title }] : []);
    if (!projects.length) {
      throw new Error("todoist-fast-card: 'projects' (a list of {entity, name}) is required");
    }
    this._config = {
      due_date_filter: "all",
      due_window_start_days: null,
      due_window_end_days: null,
      hide_empty_projects: true,
      sort_by_due_date: false,
      show_completed: true,
      show_completed_limit: null,
      show_add: true,
      show_delete: true,
      show_description: false,
      show_dates: true,
      click_to_reschedule: true,
      tap_action: { action: "none" },
      hold_action: { action: "none" },
      ...config,
      projects,
    };
    this._itemsByEntity = this._itemsByEntity || {};
    this._selectedEntity = this._selectedEntity || projects[0].entity;
    this._render();
  }

  set hass(hass) {
    const changed =
      !this._previousHass ||
      this._config.projects.some(
        (p) => this._previousHass.states[p.entity] !== hass.states[p.entity]
      );
    this._hass = hass;
    this._previousHass = hass;
    if (changed) this._render();
  }

  getCardSize() {
    return 2 + this._config.projects.length * 3;
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    const missing = this._config.projects.filter((p) => !this._hass.states[p.entity]);
    if (missing.length) {
      this.shadowRoot.innerHTML = `<ha-card>Entity not found: ${esc(missing[0].entity)}</ha-card>`;
      return;
    }
    this._fetchAllItems().then(() => this._paint());
    this._paint();
  }

  async _fetchAllItems() {
    if (!this._hass) return;
    await Promise.all(
      this._config.projects.map(async (p) => {
        const result = await this._hass.callWS({ type: "todo/item/list", entity_id: p.entity });
        this._itemsByEntity[p.entity] = result.items || [];
      })
    );
  }

  _visibleItems(entity) {
    const { due_date_filter, due_window_start_days, due_window_end_days, sort_by_due_date } = this._config;
    let items = this._itemsByEntity[entity] || [];

    if (due_date_filter === "has_due") items = items.filter((i) => !!i.due);
    else if (due_date_filter === "no_due") items = items.filter((i) => !i.due);

    if (due_window_start_days != null || due_window_end_days != null) {
      const today = startOfDay(new Date());
      const windowStart = due_window_start_days != null ? addDays(today, due_window_start_days) : null;
      const windowEnd = due_window_end_days != null ? addDays(today, due_window_end_days) : null;
      items = items.filter((i) => {
        if (!i.due) return true; // window only constrains dated tasks
        const d = startOfDay(new Date(i.due));
        if (windowStart && d < windowStart) return false;
        if (windowEnd && d > windowEnd) return false;
        return true;
      });
    }

    if (sort_by_due_date) {
      items = [...items].sort((a, b) => {
        if (!a.due && !b.due) return 0;
        if (!a.due) return 1;
        if (!b.due) return -1;
        return new Date(a.due) - new Date(b.due);
      });
    }

    return items;
  }

  // Edit mode is opened by clicking a row, so it needs a way out that does not
  // depend on the date input keeping focus. These listeners live on the
  // document because a click that lands outside the card never reaches the
  // shadow root at all.
  connectedCallback() {
    if (this._dismissEdit) return;
    this._dismissEdit = (e) => {
      if (!this._editingKey || !this.shadowRoot) return;
      // Shadow DOM retargets events at the document, so read the real path.
      const path = typeof e.composedPath === "function" ? e.composedPath() : [];
      // A click on another row is handled by that row's own listener, which
      // moves editing there. Clearing here would repaint it out from under it.
      const inRow = path.some(
        (n) => n && n.classList && n.classList.contains("row")
      );
      if (inRow) return;
      this._editingKey = null;
      this._paint();
    };
    this._dismissEditKey = (e) => {
      if (e.key !== "Escape" || !this._editingKey) return;
      this._editingKey = null;
      this._paint();
    };
    document.addEventListener("pointerdown", this._dismissEdit, true);
    document.addEventListener("keydown", this._dismissEditKey, true);
  }

  disconnectedCallback() {
    if (this._dismissEdit) {
      document.removeEventListener("pointerdown", this._dismissEdit, true);
      this._dismissEdit = null;
    }
    if (this._dismissEditKey) {
      document.removeEventListener("keydown", this._dismissEditKey, true);
      this._dismissEditKey = null;
    }
  }

  _paint() {
    if (!this.shadowRoot) return;
    const cfg = this._config;
    const accent = cfg.accent_color || "#b5482f";

    const sections = cfg.projects
      .map((p) => {
        const all = this._visibleItems(p.entity);
        const open = all.filter((i) => i.status !== "completed");
        let done = cfg.show_completed ? all.filter((i) => i.status === "completed") : [];
        if (cfg.show_completed_limit != null) done = done.slice(0, cfg.show_completed_limit);
        return { project: p, open, done };
      })
      .filter((s) => !cfg.hide_empty_projects || s.open.length || s.done.length);

    this.shadowRoot.innerHTML = `
      <style>
        @import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,600&family=Public+Sans:wght@400;500;600&display=swap');

        :host {
          --tf-accent: ${accent};
          --tf-danger: #c62828;
          --tf-bg: var(--ha-card-background, var(--card-background-color, #fff));
          --tf-text: var(--primary-text-color, #1c1a17);
          --tf-text-dim: var(--secondary-text-color, #8a8378);
          --tf-divider: var(--divider-color, rgba(0, 0, 0, 0.07));
        }

        ha-card {
          container-type: inline-size;
          background: var(--tf-bg);
          color: var(--tf-text);
          padding: 12px 12px 10px;
          font-family: "Public Sans", -apple-system, sans-serif;
          box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0, 0, 0, 0.06));
        }

        .card-title {
          display: flex;
          align-items: center;
          gap: 9px;
          margin: 0 0 18px;
          font-family: "Bricolage Grotesque", Georgia, serif;
          font-weight: 600;
          font-size: clamp(11px, 5cqw, 15px);
          letter-spacing: 0.02em;
          text-transform: uppercase;
          color: var(--tf-text-dim);
        }

        .section + .section { margin-top: 22px; }

        .heading {
          display: flex;
          align-items: baseline;
          gap: 9px;
          margin: 0 0 12px;
          padding-bottom: 10px;
          border-bottom: 1px solid var(--tf-divider);
        }

        .heading .dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--tf-accent);
          flex: none;
          transform: translateY(-1px);
        }

        .heading h3 {
          margin: 0;
          font-family: "Bricolage Grotesque", Georgia, serif;
          font-weight: 600;
          font-size: clamp(12px, 6cqw, 18px);
          letter-spacing: -0.01em;
          flex: 1;
          min-width: 0;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }

        .heading .count {
          font-size: clamp(9px, 4cqw, 12px);
          font-weight: 600;
          color: var(--tf-text-dim);
          letter-spacing: 0.03em;
        }

        .list { display: flex; flex-direction: column; }

        .row {
          display: flex;
          align-items: center;
          gap: 12px;
          padding: 8px 2px;
          border-radius: 8px;
          transition: background-color 0.15s ease;
        }

        .row:hover { background: color-mix(in srgb, var(--tf-text) 4%, transparent); }
        .row:hover .delete-btn { opacity: 1; transform: none; }

        .check-wrap {
          position: relative;
          flex: none;
          width: 21px;
          height: 21px;
          cursor: pointer;
        }

        .check-wrap input {
          position: absolute;
          inset: 0;
          margin: 0;
          opacity: 0;
          cursor: pointer;
        }

        .check-mark {
          position: absolute;
          inset: 0;
          border-radius: 50%;
          border: 1.5px solid color-mix(in srgb, var(--tf-text) 30%, transparent);
          display: flex;
          align-items: center;
          justify-content: center;
        }

        .check-mark::after {
          content: "";
          width: 5px;
          height: 9px;
          margin-top: -1px;
          border-right: 2px solid white;
          border-bottom: 2px solid white;
          transform: rotate(40deg) scale(0);
        }

        input:checked + .check-mark { background: var(--tf-accent); border-color: var(--tf-accent); }
        input:checked + .check-mark::after { transform: rotate(40deg) scale(1); }
        input:focus-visible + .check-mark { outline: 2px solid var(--tf-accent); outline-offset: 2px; }

        .task-body { flex: 1; min-width: 0; cursor: default; }
        .task-body.actionable { cursor: pointer; }
        .task-row-top { display: flex; align-items: baseline; gap: 8px; }

        .task-text {
          flex: 1;
          min-width: 0;
          font-size: clamp(10.5px, 5.5cqw, 14.5px);
          line-height: 1.4;
          overflow-wrap: break-word;
        }

        .row.completed .task-text {
          color: var(--tf-text-dim);
          text-decoration: line-through;
          text-decoration-color: color-mix(in srgb, var(--tf-text-dim) 70%, transparent);
          text-decoration-thickness: 1px;
        }

        .task-description {
          margin-top: 2px;
          font-size: clamp(9px, 5cqw, 12.5px);
          color: var(--tf-text-dim);
          line-height: 1.35;
        }

        .due-badge {
          flex: none;
          font-size: clamp(8px, 3.5cqw, 11px);
          font-weight: 600;
          letter-spacing: 0.02em;
          padding: 2px 7px;
          border-radius: 20px;
          white-space: nowrap;
        }

        .due-badge.today { color: var(--tf-accent); background: color-mix(in srgb, var(--tf-accent) 14%, transparent); }
        .due-badge.overdue { color: var(--tf-danger); background: color-mix(in srgb, var(--tf-danger) 14%, transparent); }
        .due-badge.future { color: var(--tf-text-dim); background: color-mix(in srgb, var(--tf-text-dim) 16%, transparent); }

        .due-edit,
        .project-edit {
          flex: none;
          font-family: "Public Sans", sans-serif;
          font-size: 12px;
          font-weight: 600;
          color: var(--tf-text);
          background: color-mix(in srgb, var(--tf-accent) 10%, transparent);
          border: 1px solid var(--tf-accent);
          border-radius: 6px;
          padding: 1px 6px;
          cursor: pointer;
        }

        .project-edit {
          max-width: 90px;
        }

        .delete-btn {
          flex: none;
          width: 22px;
          height: 22px;
          border: none;
          background: none;
          color: var(--tf-text-dim);
          font-size: 17px;
          line-height: 1;
          cursor: pointer;
          border-radius: 5px;
          opacity: 0;
          transform: translateX(-2px);
          transition: opacity 0.12s ease, transform 0.12s ease, color 0.12s ease, background-color 0.12s ease;
        }

        .delete-btn:hover { color: var(--tf-accent); background: color-mix(in srgb, var(--tf-accent) 12%, transparent); }

        .empty {
          padding: 10px 2px 4px;
          font-size: 13px;
          font-style: italic;
          color: var(--tf-text-dim);
        }

        .done-toggle {
          margin-top: 4px;
          padding: 6px 2px;
          font-size: 11.5px;
          font-weight: 600;
          letter-spacing: 0.05em;
          text-transform: uppercase;
          color: var(--tf-text-dim);
          cursor: pointer;
          background: none;
          border: none;
          border-top: 1px solid var(--tf-divider);
          width: 100%;
          text-align: left;
        }

        .done-toggle:hover { color: var(--tf-text); }

        .add-row {
          display: flex;
          align-items: center;
          gap: 10px;
          margin-top: 18px;
          padding-top: 14px;
          border-top: 1px solid var(--tf-divider);
        }

        .add-row button.submit {
          flex: none;
          width: 22px;
          height: 22px;
          border-radius: 50%;
          border: 1.5px dashed color-mix(in srgb, var(--tf-accent) 60%, transparent);
          background: none;
          color: var(--tf-accent);
          font-size: 15px;
          line-height: 1;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          transition: background-color 0.15s ease, border-style 0.15s ease;
        }

        .add-row button.submit:hover { background: color-mix(in srgb, var(--tf-accent) 12%, transparent); border-style: solid; }

        .add-row input[type="text"] {
          flex: 1;
          min-width: 0;
          border: none;
          border-bottom: 1px solid var(--tf-divider);
          background: none;
          color: var(--tf-text);
          font-family: "Public Sans", sans-serif;
          font-size: clamp(10.5px, 5.5cqw, 14px);
          padding: 4px 2px 6px;
          transition: border-color 0.15s ease;
        }

        .add-row input[type="text"]:focus { outline: none; border-bottom-color: var(--tf-accent); }
        .add-row input[type="text"]::placeholder { color: var(--tf-text-dim); font-style: italic; }

        .add-row select {
          flex: none;
          flex-shrink: 0;
          max-width: 160px;
          border: none;
          border-bottom: 1px solid var(--tf-divider);
          background: none;
          color: var(--tf-text-dim);
          font-family: "Public Sans", sans-serif;
          font-size: 12.5px;
          font-weight: 600;
          padding: 4px 2px 6px;
          cursor: pointer;
          text-overflow: ellipsis;
        }

        .add-row select:focus { outline: none; border-bottom-color: var(--tf-accent); }
      </style>
      <ha-card>
        ${cfg.title ? `<div class="card-title">${esc(cfg.title)}</div>` : ""}
        ${sections.map((s) => this._renderSection(s)).join("")}
        ${
          cfg.show_add
            ? `<div class="add-row">
                <button class="submit" type="button" title="Add task">+</button>
                <input type="text" placeholder="Add a task… try @today or #${esc(
                  cfg.projects[1] ? cfg.projects[1].name || "" : "project"
                )}" />
                ${
                  cfg.projects.length > 1
                    ? `<select>${cfg.projects
                        .map(
                          (p) =>
                            `<option value="${esc(p.entity)}" ${
                              p.entity === this._selectedEntity ? "selected" : ""
                            }>${esc(p.name || p.entity)}</option>`
                        )
                        .join("")}</select>`
                    : ""
                }
              </div>`
            : ""
        }
      </ha-card>
    `;

    this._wireEvents();
  }

  _wireEvents() {
    const cfg = this._config;

    this.shadowRoot.querySelectorAll(".row").forEach((row) => {
      const entity = row.dataset.entity;
      const uid = row.dataset.uid;
      row.querySelector('input[type="checkbox"]').addEventListener("change", (e) => {
        this._updateItem(entity, uid, e.target.checked ? "completed" : "needs_action");
      });
      const del = row.querySelector(".delete-btn");
      if (del) del.addEventListener("click", () => this._deleteItem(entity, uid));

      const body = row.querySelector(".task-body");
      const item = (this._itemsByEntity[entity] || []).find((i) => i.uid === uid);

      if (cfg.tap_action.action !== "none" || cfg.hold_action.action !== "none") {
        body.classList.add("actionable");
        this._bindRowActions(body, entity, item);
      } else if (cfg.click_to_reschedule) {
        body.classList.add("actionable");
        body.addEventListener("click", () => {
          this._editingKey = `${entity}::${uid}`;
          this._paint();
        });
      }

      const dateInput = row.querySelector(".due-edit");
      if (dateInput) {
        dateInput.addEventListener("click", (e) => e.stopPropagation());
        const commit = () => {
          const value = dateInput.value || null; // empty string -> clear the due date
          this._editingKey = null;
          this._updateDue(entity, uid, value);
        };
        dateInput.addEventListener("change", commit);
        dateInput.addEventListener("blur", () => {
          // No change fired (user clicked away without picking a date) — just
          // close the picker, don't touch the due date.
          if (this._editingKey === `${entity}::${uid}`) {
            this._editingKey = null;
            this._paint();
          }
        });
        dateInput.addEventListener("keydown", (e) => {
          if (e.key === "Escape") {
            this._editingKey = null;
            this._paint();
          }
        });
        dateInput.focus();
        dateInput.showPicker?.();
      }

      const projectSelect = row.querySelector(".project-edit");
      if (projectSelect) {
        projectSelect.addEventListener("click", (e) => e.stopPropagation());
        projectSelect.addEventListener("change", () => {
          const target = projectSelect.value;
          this._editingKey = null;
          if (target !== entity) this._moveItem(entity, uid, target);
          else this._paint();
        });
        // Without these the select traps edit mode: it takes focus away from
        // the date input (suppressing its blur) but had no exit of its own.
        projectSelect.addEventListener("keydown", (e) => {
          if (e.key === "Escape") {
            this._editingKey = null;
            this._paint();
          }
        });
      }
    });

    this.shadowRoot.querySelectorAll(".done-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const entity = btn.dataset.entity;
        this._showDone = this._showDone || {};
        this._showDone[entity] = !this._showDone[entity];
        this._paint();
      });
    });

    const select = this.shadowRoot.querySelector(".add-row select");
    if (select) {
      select.addEventListener("change", (e) => {
        this._selectedEntity = e.target.value;
      });
    }

    const addInput = this.shadowRoot.querySelector(".add-row input[type='text']");
    const addButton = this.shadowRoot.querySelector(".add-row button.submit");
    if (addInput && addButton) {
      const submitAdd = () => {
        const raw = addInput.value.trim();
        if (!raw) return;
        addInput.value = "";
        const parsed = parseQuickAdd(raw, cfg.projects);
        const target = parsed.entity || (select ? select.value : cfg.projects[0].entity);
        this._addItem(target, parsed.summary, parsed.due);
      };
      addButton.addEventListener("click", submitAdd);
      addInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") submitAdd();
      });
    }
  }

  // Runs this.config's tap_action on click, hold_action on a >500ms press —
  // the same distinction HA's own cards use for entity rows.
  _bindRowActions(el, entity, item) {
    const cfg = this._config;
    let pressTimer = null;
    let firedHold = false;

    const run = (actionCfg) => this._runAction(actionCfg, entity, item);

    el.addEventListener("pointerdown", () => {
      firedHold = false;
      pressTimer = setTimeout(() => {
        firedHold = true;
        run(cfg.hold_action);
      }, 500);
    });
    el.addEventListener("pointerup", () => {
      clearTimeout(pressTimer);
      if (!firedHold) run(cfg.tap_action);
    });
    el.addEventListener("pointerleave", () => clearTimeout(pressTimer));
  }

  _runAction(actionCfg, entity, item) {
    if (!actionCfg || actionCfg.action === "none") return;
    const vars = { "%entity%": entity, "%uid%": item?.uid || "", "%summary%": item?.summary || "" };
    const substitute = (val) => {
      if (typeof val === "string") {
        return Object.entries(vars).reduce((s, [k, v]) => s.split(k).join(v), val);
      }
      if (Array.isArray(val)) return val.map(substitute);
      if (val && typeof val === "object") {
        return Object.fromEntries(Object.entries(val).map(([k, v]) => [k, substitute(v)]));
      }
      return val;
    };

    if (actionCfg.action === "perform-action" || actionCfg.action === "call-service") {
      const [domain, service] = (actionCfg.perform_action || actionCfg.service || "").split(".");
      if (!domain || !service) return;
      this._hass.callService(domain, service, substitute(actionCfg.data || actionCfg.service_data || {}), substitute(actionCfg.target || undefined));
    } else if (actionCfg.action === "navigate" && actionCfg.navigation_path) {
      history.pushState(null, "", actionCfg.navigation_path);
      window.dispatchEvent(new CustomEvent("location-changed"));
    } else if (actionCfg.action === "url" && actionCfg.url_path) {
      window.open(actionCfg.url_path, "_blank");
    }
  }

  _renderSection({ project, open, done }) {
    const showDone = this._showDone && this._showDone[project.entity];
    return `
      <div class="section">
        <div class="heading">
          <span class="dot"></span>
          <h3>${esc(project.name || project.entity)}</h3>
          ${open.length ? `<span class="count">${open.length}</span>` : ""}
        </div>
        <div class="list">
          ${
            open.length
              ? open.map((item) => this._renderRow(project.entity, item)).join("")
              : `<div class="empty">Nothing left${done.length ? "" : " yet"}.</div>`
          }
        </div>
        ${
          done.length
            ? `<button class="done-toggle" type="button" data-entity="${esc(project.entity)}">${
                showDone ? "Hide" : "Show"
              } ${done.length} completed</button>
               ${
                 showDone
                   ? `<div class="list">${done
                       .map((item) => this._renderRow(project.entity, item))
                       .join("")}</div>`
                   : ""
               }`
            : ""
        }
      </div>
    `;
  }

  _renderRow(entity, item) {
    const cfg = this._config;
    const completed = item.status === "completed";
    const bucket = dueBucket(item.due);
    const badge = cfg.show_dates ? dueLabel(item.due, bucket) : "";
    const editing = this._editingKey === `${entity}::${item.uid}`;
    const isoDate = item.due ? new Date(item.due).toISOString().slice(0, 10) : "";
    return `
      <div class="row ${completed ? "completed" : ""} ${editing ? "editing" : ""}" data-entity="${esc(entity)}" data-uid="${esc(item.uid)}">
        <label class="check-wrap">
          <input type="checkbox" ${completed ? "checked" : ""} />
          <span class="check-mark"></span>
        </label>
        <div class="task-body">
          <div class="task-row-top">
            <span class="task-text">${esc(item.summary)}</span>
            ${
              editing
                ? `<input type="date" class="due-edit" value="${esc(isoDate)}" />` +
                  (cfg.projects.length > 1
                    ? `<select class="project-edit">${cfg.projects
                        .map(
                          (p) =>
                            `<option value="${esc(p.entity)}" ${p.entity === entity ? "selected" : ""}>${esc(p.name || p.entity)}</option>`
                        )
                        .join("")}</select>`
                    : "")
                : badge && !completed
                ? `<span class="due-badge ${bucket}">${esc(badge)}</span>`
                : ""
            }
          </div>
          ${
            cfg.show_description && item.description
              ? `<div class="task-description">${esc(item.description)}</div>`
              : ""
          }
        </div>
        ${cfg.show_delete ? `<button class="delete-btn" title="Delete">&times;</button>` : ""}
      </div>
    `;
  }

  async _updateItem(entity, uid, status) {
    const items = this._itemsByEntity[entity] || [];
    const item = items.find((i) => i.uid === uid);
    if (!item) return;
    // Optimistic local repaint — the real state confirmation follows from
    // the entity itself, which the integration already updates instantly.
    item.status = status;
    this._paint();
    await this._hass.callService("todo", "update_item", { entity_id: entity, item: uid, status });
    await this._fetchAllItems();
    this._paint();
  }

  async _updateDue(entity, uid, due) {
    const items = this._itemsByEntity[entity] || [];
    const item = items.find((i) => i.uid === uid);
    if (!item) return;
    const prior = item.due;
    item.due = due;
    this._paint();
    const data = { entity_id: entity, item: uid, due_date: due };
    await this._hass.callService("todo", "update_item", data).catch(() => {
      item.due = prior;
      this._paint();
    });
    await this._fetchAllItems();
    this._paint();
  }

  async _moveItem(entity, uid, targetEntity) {
    const items = this._itemsByEntity[entity] || [];
    const index = items.findIndex((i) => i.uid === uid);
    if (index === -1) return;
    // Optimistic move: pull the item out of the source list and into the
    // target list immediately, same pattern as _updateDue.
    const [item] = items.splice(index, 1);
    (this._itemsByEntity[targetEntity] || (this._itemsByEntity[targetEntity] = [])).push(item);
    this._paint();
    await this._hass
      .callService("todoist_fast", "move_task", {
        entity_id: entity,
        item: uid,
        target_entity_id: targetEntity,
      })
      .catch(() => {
        items.splice(index, 0, item);
        this._itemsByEntity[targetEntity] = (this._itemsByEntity[targetEntity] || []).filter(
          (i) => i.uid !== uid
        );
        this._paint();
      });
    await this._fetchAllItems();
    this._paint();
  }

  async _deleteItem(entity, uid) {
    this._itemsByEntity[entity] = (this._itemsByEntity[entity] || []).filter((i) => i.uid !== uid);
    this._paint();
    await this._hass.callService("todo", "remove_item", { entity_id: entity, item: uid });
  }

  async _addItem(entity, summary, due) {
    const data = { entity_id: entity, item: summary };
    if (due) data.due_date = due;
    await this._hass.callService("todo", "add_item", data);
    await this._fetchAllItems();
    this._paint();
  }
}

customElements.define("todoist-fast-card", TodoistFastCard);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "todoist-fast-card",
  name: "Todoist Fast Card",
  description: "Fast multi-project Todoist list backed by the todoist_fast integration",
});
