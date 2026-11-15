import { Navigate, useNavigate, useParams } from 'react-router-dom';

import Button from '../components/Button';
import TraitDetailView from '../components/TraitDetailView';
import useTraitDetail from '../hooks/useTraitDetail';

function TraitDetailPage() {
  const { traitId = '' } = useParams();
  const navigate = useNavigate();
  const { traitDetail, errorMessage, isLoading } = useTraitDetail(traitId);
  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
      return;
    }

    navigate('/traits');
  };

  if (!traitId) {
    return <Navigate to="/traits" replace />;
  }

  if (isLoading) {
    return <div className="ui-empty-state">Loading trait detail...</div>;
  }

  if (errorMessage) {
    return (
      <div className="ui-panel-error flex justify-between items-center">
        <p>{errorMessage}</p>
        <Button onClick={handleBack}>Go back</Button>
      </div>
    );
  }

  if (traitDetail === null || Object.keys(traitDetail).length === 0) {
    return (
      <div className="ui-empty-state flex justify-between items-center">
        <p>No detail available for this trait.</p>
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

      <TraitDetailView traitDetail={traitDetail} />
    </div>
  );
}

export default TraitDetailPage;
