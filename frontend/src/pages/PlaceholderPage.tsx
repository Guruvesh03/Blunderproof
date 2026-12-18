import { Link, useSearchParams } from "react-router-dom";
import styles from "./PlaceholderPage.module.css";

interface PlaceholderPageProps {
  title: string;
  phaseNote: string;
  description: string;
}

export function PlaceholderPage({ title, phaseNote, description }: PlaceholderPageProps) {
  const [searchParams] = useSearchParams();
  const category = searchParams.get("category");

  return (
    <section className={styles.wrapper}>
      <header className={styles.header}>
        <span className="section-label">{phaseNote}</span>
        <h1>{title}</h1>
      </header>
      <div className={`panel ${styles.card}`}>
        <p className={styles.body}>{description}</p>
        {category && (
          <p className={`mono ${styles.body}`}>
            Selected drill category: {category.replace(/_/g, " ")}
          </p>
        )}
        <div className={styles.actions}>
          <Link to="/games" className="btn btn-secondary">
            Return to Games
          </Link>
        </div>
      </div>
    </section>
  );
}
