import { Link } from 'react-router-dom';
import { Empty } from '../components/ui';

export function NotFoundPage() {
  return (
    <div className="page">
      <Empty title="Page not found">
        <p>
          <Link to="/">Back to the overview</Link>
        </p>
      </Empty>
    </div>
  );
}
