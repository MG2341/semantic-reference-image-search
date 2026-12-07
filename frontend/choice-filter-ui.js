export function setupMultiChoiceFilter({ filter, root, optionsUrl, text }) {
  const optionsContainer = root.querySelector(".filter-options");
  const selectionCount = root.querySelector("[data-filter-count]");
  const status = root.querySelector(".filter-status");
  const retry = root.querySelector("[data-filter-retry]");
  const selectAll = document.createElement("input");
  selectAll.type = "checkbox";
  selectAll.className = "filter-select-all";
  selectAll.setAttribute("aria-label", text.selectAll);
  selectAll.checked = true;
  root.querySelector("summary").prepend(selectAll);
  let loaded = false;
  let pendingLoad = null;
  let selectAllWhenLoaded = true;

  function updateSelection() {
    const choices = optionsContainer.querySelectorAll('input[type="checkbox"]');
    const selectedCount = filter.value.length;
    selectAll.checked = choices.length > 0 && selectedCount === choices.length;
    selectAll.indeterminate = selectedCount > 0 && selectedCount < choices.length;
    selectAll.disabled = choices.length === 0;
    selectionCount.textContent = text.selectionCount(selectedCount, choices.length);
  }

  selectAll.addEventListener("click", (event) => event.stopPropagation());
  selectAll.addEventListener("change", () => {
    selectAllWhenLoaded = selectAll.checked;
    if (!loaded) {
      loadOptions();
      return;
    }
    const choices = [...optionsContainer.querySelectorAll('input[type="checkbox"]')];
    choices.forEach((choice) => { choice.checked = selectAll.checked; });
    filter.setValue(selectAll.checked ? choices.map((choice) => choice.value) : []);
    updateSelection();
  });

  function loadOptions() {
    if (loaded) return Promise.resolve();
    if (pendingLoad) return pendingLoad;
    pendingLoad = fetchOptions().finally(() => { pendingLoad = null; });
    return pendingLoad;
  }

  async function fetchOptions() {
    retry.hidden = true;
    status.textContent = text.loading;
    try {
      const response = await fetch(optionsUrl);
      if (!response.ok) throw new Error("Filter options request failed");
      const options = await response.json();
      if (!Array.isArray(options) ||
          options.some((option) => typeof option !== "string" || !option.trim())) {
        throw new Error("Invalid filter options response");
      }
      filter.setOptions(options);
      const labels = document.createDocumentFragment();
      for (const option of filter.value) {
        const label = document.createElement("label");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.value = option;
        checkbox.checked = true;
        checkbox.addEventListener("change", () => {
          const selected = filter.value.filter((value) => value !== option);
          if (checkbox.checked) selected.push(option);
          filter.setValue(selected);
          updateSelection();
        });
        label.append(checkbox, document.createTextNode(option));
        labels.append(label);
      }
      optionsContainer.replaceChildren(labels);
      if (!selectAllWhenLoaded) {
        optionsContainer.querySelectorAll('input[type="checkbox"]').forEach((choice) => {
          choice.checked = false;
        });
        filter.setValue([]);
      }
      loaded = true;
      updateSelection();
      status.textContent = options.length ? "" : text.empty;
    } catch (error) {
      console.error(`${filter.name} options failed:`, error);
      status.textContent = text.failed;
      retry.hidden = false;
      selectAllWhenLoaded = true;
      selectAll.checked = true;
      selectAll.indeterminate = false;
      root.open = true;
    }
  }

  root.addEventListener("toggle", () => {
    if (root.open && retry.hidden) loadOptions();
  });
  retry.addEventListener("click", loadOptions);
  return { waitForOptions: () => pendingLoad || Promise.resolve() };
}
