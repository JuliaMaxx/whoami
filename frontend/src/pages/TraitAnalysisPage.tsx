import { Navigate, useNavigate, useParams } from 'react-router-dom';

import LinkButton from '../components/LinkButton';
import TraitAnalysisView from '../components/TraitAnalysisView';
import { useAnalysisSession } from '../context/useAnalysisSession';
import Button from '../components/Button';
import useTraitDetailAnalysis from '../hooks/useTraitDetailAnalysis';

function TraitAnalysisPage() {
  const { traitId = '' } = useParams();
  const { selectedFile } = useAnalysisSession();
  const navigate = useNavigate();
  const fileForDetail = selectedFile;
  const { traitDetail, errorMessage, isLoading } = useTraitDetailAnalysis(
    fileForDetail,
    traitId,
  );

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
      return;
    }

    navigate('/analysis');
  };

  if (!traitId) {
    return <Navigate to="/analysis" replace />;
  }

  if (!selectedFile) {
    return <Navigate to="/" replace />;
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

  const trait = traitDetail.trait;
  const analysis = traitDetail.analysis;

  return (
    <div className="ui-page-stack">
      <div className="ui-page-toolbar">
        <div>
          <Button
            type="button"
            variant="secondary"
            onClick={handleBack}
            className="mr-sm"
          >
            Go back
          </Button>
          <LinkButton to={`/traits/${trait.id}`} variant="secondary">
            See full trait breakdown
          </LinkButton>
        </div>
        <p className="ui-paragraph-faint">{selectedFile.name}</p>
      </div>

      <TraitAnalysisView trait={trait} analysis={analysis} />
    </div>
  );
}

export default TraitAnalysisPage;
