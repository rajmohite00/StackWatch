import { FormSkeleton, PageHeaderSkeleton } from "@/components/feedback/loading-skeletons";

export default function AccountLoading() {
  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      <PageHeaderSkeleton withAction={false} />
      <FormSkeleton fields={3} />
    </div>
  );
}
