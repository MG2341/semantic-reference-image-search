export function setupMultiChoiceFilter({ filter, root, optionsUrl, text }) {
  const optionsContainer = root.querySelector(".filter-options");
  const selectionCount = root.querySelector("[data-filter-count]");
  const status = root.querySelector(".filter-status");
  const retry = root.querySelector("[data-filter-retry]");
  let loaded = false;
  let loading = false;

  async function loadOptions() {
    if (loaded || loading) return;
    loading = true;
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
      const labelsCount = filter.value.length;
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
          selectionCount.textContent = text.selectionCount(filter.value.length, labelsCount);
        });
        label.append(checkbox, document.createTextNode(option));
        labels.append(label);
      }
      optionsContainer.replaceChildren(labels);
      loaded = true;
      status.textContent = options.length ? "" : text.empty;
    } catch (error) {
      console.error(`${filter.name} options failed:`, error);
      status.textContent = text.failed;
      retry.hidden = false;
    } finally {
      loading = false;
    }
  }

  root.addEventListener("toggle", () => {
    if (root.open) loadOptions();
  });
  retry.addEventListener("click", loadOptions);
}
