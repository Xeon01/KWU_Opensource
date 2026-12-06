import { Link } from 'react-router-dom';
import { MapPin, ArrowLeftRight, ChartNoAxesColumn, Compass, UsersRound, ArrowLeft, Wrench } from 'lucide-react';
import Badge from '../components/ui/Badge.jsx';
import PageHeader from '../components/ui/PageHeader.jsx';
import EmptyState from '../components/ui/EmptyState.jsx';
import { PATHS } from '../routes/paths.js';

/** Integration slots for team-owned pages. Replace route elements in App.jsx as PRs arrive. */
const features = {
  trip: { title: '여행 상세', owner: '송유홍', icon: UsersRound, description: '여행 상세 정보 및 참가자 관리 기능을 연결할 자리입니다.' },
  places: { title: '장소 / 지도', owner: '최필립', icon: MapPin, description: '여행 장소 검색·지도·날씨·환율 화면을 연결할 자리입니다.' },
  settlement: { title: '자동 정산', owner: '양윤정', icon: ArrowLeftRight, description: '정산 계산과 송금 관계 최소화 알고리즘을 연결할 자리입니다.' },
  statistics: { title: '여행 통계', owner: '진미주', icon: ChartNoAxesColumn, description: '개인별·카테고리별 지출 통계와 차트를 연결할 자리입니다.' },
};

export default function FeaturePlaceholderPage({ feature }) {
  const definition = features[feature];
  const Icon = definition.icon;

  return (
    <div className="feature-page">
      <Link to={PATHS.dashboard} className="feature-page__back"><ArrowLeft size={16} /> 대시보드로 돌아가기</Link>
      <PageHeader eyebrow="FEATURE INTEGRATION" title={definition.title} description={definition.description} />
      <div className="feature-panel">
        <div className="feature-panel__header"><Badge tone="sand">팀원 기능 연결 대기</Badge><span><Wrench size={15} /> 담당: {definition.owner}</span></div>
        <EmptyState icon={Icon} title="이 페이지는 아직 준비 중이에요" description="공통 레이아웃과 경로는 구성되었습니다. 담당 팀원의 컴포넌트가 완성되면 이 화면을 교체합니다." action="대시보드로 돌아가기" to={PATHS.dashboard} />
      </div>
    </div>
  );
}
