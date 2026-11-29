type Props = {
  categories: string[];
  selected: string;
  onSelect: (category: string) => void;
};

export default function CategoryFilters({
  categories,
  selected,
  onSelect,
}: Props) {
  const filters = ["All Words", ...categories];

  return (
    <div className="sign-category-filters" aria-label="Filter by category">
      {filters.map(category => (
        <button
          key={category}
          type="button"
          className={`sign-category-chip${selected === category ? " is-active" : ""}`}
          aria-pressed={selected === category}
          onClick={() => onSelect(category)}
        >
          {category}
        </button>
      ))}
    </div>
  );
}
