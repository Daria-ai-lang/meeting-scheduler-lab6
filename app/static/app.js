const state = {
  meetings: [],
  activeMeetingId: null,
};

const slotsContainer = document.getElementById("slots-container");
const createForm = document.getElementById("create-meeting-form");
const createMessage = document.getElementById("create-message");
const meetingsListEl = document.getElementById("meetings-list");
const detailPanelEl = document.getElementById("detail-panel");

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function addSlotRow(dateVal = "", startVal = "18:00", endVal = "19:30", noteVal = "") {
  const row = document.createElement("div");
  row.className = "slot-row";
  row.innerHTML = `
    <label class="full-width">
      Дата
      <input type="date" class="slot-date" required value="${escapeHtml(dateVal)}" />
    </label>
    <label>
      Начало
      <input type="time" class="slot-start" required value="${escapeHtml(startVal)}" />
    </label>
    <label>
      Окончание
      <input type="time" class="slot-end" required value="${escapeHtml(endVal)}" />
    </label>
    <label class="full-width">
      Комментарий
      <input type="text" class="slot-note" maxlength="120" placeholder="Онлайн / аудитория 302" value="${escapeHtml(noteVal)}" />
    </label>
    <div class="slot-row-footer">
      <button type="button" class="btn btn-small btn-danger remove-slot-btn">Удалить слот</button>
    </div>
  `;
  row.querySelector(".remove-slot-btn").addEventListener("click", () => {
    if (slotsContainer.children.length > 1) {
      row.remove();
    }
  });
  slotsContainer.appendChild(row);
}

function resetDefaultSlots() {
  slotsContainer.innerHTML = "";
  const today = new Date();
  const d1 = new Date(today.getTime() + 86400000).toISOString().slice(0, 10);
  const d2 = new Date(today.getTime() + 2 * 86400000).toISOString().slice(0, 10);
  addSlotRow(d1, "18:00", "19:30", "Вечерний слот");
  addSlotRow(d2, "15:00", "16:30", "Дневной слот");
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (response.status === 204) {
    return null;
  }
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item.msg).join("; ")
      : data.detail || "Произошла ошибка запроса";
    throw new Error(detail);
  }
  return data;
}

async function loadMeetings() {
  state.meetings = await apiRequest("/api/meetings");
  renderMeetingsList();
}

function renderMeetingsList() {
  if (!state.meetings.length) {
    meetingsListEl.innerHTML = `<p class="meta">Пока нет ни одного опроса. Создайте первый выше.</p>`;
    return;
  }

  meetingsListEl.innerHTML = state.meetings
    .map((m) => {
      const isActive = m.id === state.activeMeetingId;
      const badgeClass = m.status === "finalized" ? "badge-finalized" : "badge-open";
      const badgeText = m.status === "finalized" ? "Время выбрано" : "Идёт голосование";
      return `
        <div class="meeting-card ${isActive ? "active" : ""}" data-id="${m.id}">
          <div class="meeting-card-top">
            <h3>${escapeHtml(m.title)}</h3>
            <span class="badge ${badgeClass}">${badgeText}</span>
          </div>
          <div class="meta">
            Организатор: ${escapeHtml(m.organizer)} · Слотов: ${m.slots_count} · Участников: ${m.participants_count}
          </div>
        </div>
      `;
    })
    .join("");

  meetingsListEl.querySelectorAll(".meeting-card").forEach((card) => {
    card.addEventListener("click", () => {
      const id = Number(card.dataset.id);
      selectMeeting(id);
    });
  });
}

async function selectMeeting(meetingId) {
  state.activeMeetingId = meetingId;
  renderMeetingsList();
  const meeting = await apiRequest(`/api/meetings/${meetingId}`);
  renderMeetingDetail(meeting);
}

function formatChoice(choice) {
  if (choice === "yes") return `<span class="vote-yes">Удобно</span>`;
  if (choice === "maybe") return `<span class="vote-maybe">Возможно</span>`;
  if (choice === "no") return `<span class="vote-no">Нет</span>`;
  return `<span class="meta">—</span>`;
}

function renderMeetingDetail(meeting) {
  const isFinalized = meeting.status === "finalized";
  const statusBadge = isFinalized
    ? `<span class="badge badge-finalized">Итоговое время зафиксировано</span>`
    : `<span class="badge badge-open">Голосование открыто</span>`;

  const slotHeaders = meeting.slots
    .map((slot) => {
      const isSelected = meeting.selected_slot_id === slot.id;
      const cls = isSelected ? "col-selected" : slot.is_best ? "col-best" : "";
      const tag = isSelected
        ? `<div class="badge badge-finalized">Выбрано</div>`
        : slot.is_best
        ? `<div class="badge badge-best">Лучший слот</div>`
        : "";
      return `
        <th class="${cls}">
          <div><strong>${escapeHtml(slot.slot_date)}</strong></div>
          <div>${escapeHtml(slot.start_time)}–${escapeHtml(slot.end_time)}</div>
          ${slot.note ? `<div class="meta">${escapeHtml(slot.note)}</div>` : ""}
          ${tag}
        </th>
      `;
    })
    .join("");

  const participantRows = meeting.participants.length
    ? meeting.participants
        .map((p) => {
          const cells = meeting.slots
            .map((slot) => {
              const isSelected = meeting.selected_slot_id === slot.id;
              const cls = isSelected ? "col-selected" : slot.is_best ? "col-best" : "";
              return `<td class="${cls}">${formatChoice(p.choices[slot.id])}</td>`;
            })
            .join("");
          return `<tr><td><strong>${escapeHtml(p.participant_name)}</strong></td>${cells}</tr>`;
        })
        .join("")
    : `<tr><td colspan="${meeting.slots.length + 1}" class="meta">Пока никто не проголосовал</td></tr>`;

  const totalsCells = meeting.slots
    .map((slot) => {
      const isSelected = meeting.selected_slot_id === slot.id;
      const cls = isSelected ? "col-selected" : slot.is_best ? "col-best" : "";
      const finalizeBtn = !isFinalized
        ? `<div style="margin-top:8px"><button class="btn btn-small btn-success finalize-slot-btn" data-slot-id="${slot.id}">Выбрать это время</button></div>`
        : "";
      return `
        <td class="${cls}">
          <div class="vote-yes">Да: ${slot.yes_count}</div>
          <div class="vote-maybe">Возможно: ${slot.maybe_count}</div>
          <div class="vote-no">Нет: ${slot.no_count}</div>
          <div class="meta">Балл: ${slot.score}</div>
          ${finalizeBtn}
        </td>
      `;
    })
    .join("");

  const voteSection = isFinalized
    ? `<div class="vote-box"><p class="meta">Голосование закрыто, итоговый слот зафиксирован организатором.</p></div>`
    : `
      <div class="vote-box">
        <h3>Проголосовать (или обновить свой голос)</h3>
        <form id="vote-form">
          <label>
            Ваше имя *
            <input type="text" id="participant-name" required maxlength="80" placeholder="Например: Алексей" />
          </label>
          <div class="vote-slots-grid">
            ${meeting.slots
              .map(
                (slot) => `
              <div class="vote-slot-card">
                <div><strong>${escapeHtml(slot.slot_date)}</strong></div>
                <div class="meta">${escapeHtml(slot.start_time)}–${escapeHtml(slot.end_time)}</div>
                <select class="slot-choice-select" data-slot-id="${slot.id}">
                  <option value="yes">Удобно (Да)</option>
                  <option value="maybe">Возможно</option>
                  <option value="no">Не подходит (Нет)</option>
                </select>
              </div>
            `
              )
              .join("")}
          </div>
          <button type="submit" class="btn btn-primary">Отправить голос</button>
          <div id="vote-message" class="message" aria-live="polite"></div>
        </form>
      </div>
    `;

  detailPanelEl.innerHTML = `
    <div class="detail-header">
      <div>
        <h2>${escapeHtml(meeting.title)}</h2>
        ${statusBadge}
        <p class="meta">Организатор: ${escapeHtml(meeting.organizer)}</p>
        ${meeting.description ? `<p>${escapeHtml(meeting.description)}</p>` : ""}
      </div>
      <button id="delete-meeting-btn" class="btn btn-small btn-danger">Удалить опрос</button>
    </div>

    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Участник</th>
            ${slotHeaders}
          </tr>
        </thead>
        <tbody>
          ${participantRows}
        </tbody>
        <tfoot>
          <tr>
            <td><strong>Итого</strong></td>
            ${totalsCells}
          </tr>
        </tfoot>
      </table>
    </div>

    ${voteSection}
  `;

  document.getElementById("delete-meeting-btn").addEventListener("click", async () => {
    await apiRequest(`/api/meetings/${meeting.id}`, { method: "DELETE" });
    state.activeMeetingId = null;
    detailPanelEl.innerHTML = `
      <div class="empty-state">
        <h2>Опрос удалён</h2>
        <p>Выберите другой опрос слева или создайте новый.</p>
      </div>
    `;
    await loadMeetings();
  });

  detailPanelEl.querySelectorAll(".finalize-slot-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const slotId = Number(btn.dataset.slotId);
      const updated = await apiRequest(`/api/meetings/${meeting.id}/finalize`, {
        method: "POST",
        body: JSON.stringify({ slot_id: slotId }),
      });
      await loadMeetings();
      renderMeetingDetail(updated);
    });
  });

  const voteForm = document.getElementById("vote-form");
  if (voteForm) {
    voteForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const voteMessage = document.getElementById("vote-message");
      voteMessage.textContent = "";
      voteMessage.className = "message";

      const participantName = document.getElementById("participant-name").value.trim();
      const votes = Array.from(voteForm.querySelectorAll(".slot-choice-select")).map((sel) => ({
        slot_id: Number(sel.dataset.slotId),
        choice: sel.value,
      }));

      try {
        const updated = await apiRequest(`/api/meetings/${meeting.id}/votes`, {
          method: "POST",
          body: JSON.stringify({ participant_name: participantName, votes }),
        });
        await loadMeetings();
        renderMeetingDetail(updated);
      } catch (err) {
        voteMessage.textContent = err.message;
        voteMessage.classList.add("error");
      }
    });
  }
}

createForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  createMessage.textContent = "";
  createMessage.className = "message";

  const slots = Array.from(slotsContainer.querySelectorAll(".slot-row")).map((row) => ({
    slot_date: row.querySelector(".slot-date").value,
    start_time: row.querySelector(".slot-start").value,
    end_time: row.querySelector(".slot-end").value,
    note: row.querySelector(".slot-note").value,
  }));

  const payload = {
    title: document.getElementById("meeting-title").value,
    organizer: document.getElementById("meeting-organizer").value,
    description: document.getElementById("meeting-description").value,
    slots,
  };

  try {
    const created = await apiRequest("/api/meetings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    createForm.reset();
    resetDefaultSlots();
    createMessage.textContent = "Опрос успешно создан!";
    createMessage.classList.add("success");
    await loadMeetings();
    await selectMeeting(created.id);
  } catch (err) {
    createMessage.textContent = err.message;
    createMessage.classList.add("error");
  }
});

document.getElementById("add-slot-btn").addEventListener("click", () => {
  const today = new Date();
  const nextDate = new Date(today.getTime() + 3 * 86400000).toISOString().slice(0, 10);
  addSlotRow(nextDate, "19:00", "20:30", "");
});

document.getElementById("refresh-btn").addEventListener("click", loadMeetings);

document.getElementById("demo-btn").addEventListener("click", async () => {
  const created = await apiRequest("/api/meetings", {
    method: "POST",
    body: JSON.stringify({
      title: "Встреча киноклуба: выбор фильма на декабрь",
      organizer: "Мария",
      description: "Обсудим программу показов и распределим роли на вечер",
      slots: [
        { slot_date: "2026-12-16", start_time: "18:00", end_time: "19:30", note: "Коворкинг, 2 этаж" },
        { slot_date: "2026-12-17", start_time: "19:00", end_time: "20:30", note: "Онлайн-звонок" },
        { slot_date: "2026-12-19", start_time: "14:00", end_time: "15:30", note: "Выходной день" },
      ],
    }),
  });

  const [s1, s2, s3] = created.slots.map((s) => s.id);
  await apiRequest(`/api/meetings/${created.id}/votes`, {
    method: "POST",
    body: JSON.stringify({
      participant_name: "Анна",
      votes: [
        { slot_id: s1, choice: "yes" },
        { slot_id: s2, choice: "yes" },
        { slot_id: s3, choice: "no" },
      ],
    }),
  });
  await apiRequest(`/api/meetings/${created.id}/votes`, {
    method: "POST",
    body: JSON.stringify({
      participant_name: "Дмитрий",
      votes: [
        { slot_id: s1, choice: "maybe" },
        { slot_id: s2, choice: "yes" },
        { slot_id: s3, choice: "yes" },
      ],
    }),
  });

  await loadMeetings();
  await selectMeeting(created.id);
});

resetDefaultSlots();
loadMeetings();
