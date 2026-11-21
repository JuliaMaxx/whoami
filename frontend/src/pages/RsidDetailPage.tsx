import { Navigate, useNavigate, useParams } from 'react-router-dom';

import Button from '../components/Button';
import RsidDetailView from '../components/RsidDetailView';
import useRsidDetail from '../hooks/useRsidDetail';

function RsidDetailPage() {
  const { rsid = '' } = useParams();
  const navigate = useNavigate();
  const { detail, errorMessage, isLoading } = useRsidDetail(rsid);

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
      return;
    }

    navigate('/rsids');
  };

  if (!rsid) {
    return <Navigate to="/rsids" replace />;
  }

  if (isLoading) {
    return <div className="ui-empty-state">Loading rsID detail...</div>;
  }

  if (errorMessage) {
    return (
      <div className="ui-panel-error flex justify-between items-center">
        <p>{errorMessage}</p>
        <Button onClick={handleBack}>Go back</Button>
      </div>
    );
  }

  if (detail === null || Object.keys(detail).length === 0) {
    return (
      <div className="ui-empty-state flex justify-between items-center">
        <p>No detail available for this rsID.</p>
        <Button onClick={handleBack}>Go back</Button>
      </div>
    );
  }

  return (
    <div className="ui-page-stack">
      <div className="ui-page-toolbar">
        <Button type="button" variant="secondary" onClick={handleBack}>
          Go back
        </Button>
      </div>

      <RsidDetailView detail={detail} />
    </div>
  );
}

export default RsidDetailPage;
