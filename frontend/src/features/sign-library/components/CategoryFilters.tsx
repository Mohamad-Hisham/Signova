type Props = {
  categories: string[];
  selected: string | null;
  onSelect: (category: string | null) => void;
};

export default function CategoryFilters({ categories, selected, onSelect }: Props) {
  return (
    <div className="sign-category-filters" role="group" aria-label="Filter by category">
      {[null, ...categories].map(category => (
        <button
          key={category ?? "all-categories"}
          type="button"
          className={`sign-category-chip${selected === category ? " is-active" : ""}`}
          aria-pressed={selected === category}
          onClick={() => onSelect(category)}
        >
          {category ?? "All categories"}
        </button>
      ))}
    </div>
  );
}
