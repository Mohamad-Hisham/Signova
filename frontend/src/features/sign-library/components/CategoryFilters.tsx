type Props = {
  categories: string[];
  selected: string | null;
  /**
   * Change the active category filter.
   *
   * @param category - Category name, or null to show all categories.
   */
  onSelect: (category: string | null) => void;
};

/**
 * Render the available category filters and highlight the current choice.
 *
 * @param props - Available category strings, selected category or null, and selection callback.
 * @returns React group of accessible filter buttons.
 */
export default function CategoryFilters({ categories, selected, onSelect }: Props) {
  return (
    /**
     * Render one category button and reflect its selection state.
     *
     * @param category - Category name, or null for the all-categories option.
     * @returns React filter button for that option.
     */
    <div className="sign-category-filters" role="group" aria-label="Filter by category">
      {[null, ...categories].map(category => (
        <button
          key={category ?? "all-categories"}
          type="button"
          className={`sign-category-chip${selected === category ? " is-active" : ""}`}
          aria-pressed={selected === category}
          /** Apply the category associated with the clicked button. */
          onClick={() => onSelect(category)}
        >
          {category ?? "All categories"}
        </button>
      ))}
    </div>
  );
}
