import { RestaurantPage } from "../../../components/discovery";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <RestaurantPage id={(await params).id} />;
}
