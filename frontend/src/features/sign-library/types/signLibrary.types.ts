export type SignMediaType = "image" | "video" | "illustration";

export type SignWord = {
  id: string;
  arabicWord: string;
  englishWord?: string;
  category: string;
  imageUrl?: string;
  mediaType: SignMediaType;
  description?: string;
  gestureInstructions?: string[];
  tags: string[];
  isApproved: boolean;
};
