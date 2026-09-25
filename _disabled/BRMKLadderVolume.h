// BRMK Bridge - a climbing system of our own.
//
// Why not bIsClimbable. The AStaticMeshProp::bIsClimbable flag provides the
// "pull yourself up onto an object" mechanic: all six stock climbable props
// are bulky objects (container, barrier, railcar) climbed onto FROM ABOVE.
// Tested on the map: neither our ladder nor the stock container itself, placed
// next to it, lets the character climb. So this is not the right mechanism.
//
// Why this will work. ABaseCharacter derives from ACharacter, and
// UBaseCharacterMovementComponent from UCharacterMovementComponent. So the
// Brick Rigs character is an ordinary UE Character, and its movement mode can
// be switched with the plain engine API, without touching the game classes.
// This matters: our game headers come from ModKit 1.8.4, while the ModKit
// itself is 1.10.7, so linking against the game module would be risky.
//
// How it behaves. While the character is inside the volume, its movement mode
// is MOVE_Flying: it moves where the player looks, so "look up and walk
// forward" climbs the ladder. On leaving the volume the mode is restored,
// and the character steps onto the roof or falls, depending on where it left.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "BRMKLadderVolume.generated.h"

class UBoxComponent;

UCLASS(Blueprintable)
class BRMKBRIDGE_API ABRMKLadderVolume : public AActor
{
	GENERATED_BODY()

public:
	ABRMKLadderVolume();

	/** The volume inside which climbing works. */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "BRMK|Ladder")
	UBoxComponent* Trigger;

	/**
	 * How high above the volume a character still counts as "on the ladder".
	 * Needed so that it does not fall back down when exiting at the top.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK|Ladder")
	float TopTolerance;

	/** Volume size, so that ladders can be placed from a script. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	void SetBoxExtent(FVector NewExtent);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	FVector GetBoxExtent() const;

	/** How many characters are inside now - to check the volume catches them. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	int32 GetOccupantCount() const;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;

	UFUNCTION()
	void HandleBeginOverlap(UPrimitiveComponent* OverlappedComp, AActor* Other,
		UPrimitiveComponent* OtherComp, int32 OtherBodyIndex,
		bool bFromSweep, const FHitResult& Sweep);

	UFUNCTION()
	void HandleEndOverlap(UPrimitiveComponent* OverlappedComp, AActor* Other,
		UPrimitiveComponent* OtherComp, int32 OtherBodyIndex);

private:
	/** Who is climbing now. Weak pointers, so characters are not kept alive. */
	UPROPERTY()
	TArray<TWeakObjectPtr<class ACharacter>> Occupants;

	void EnterClimb(ACharacter* Character);
	void LeaveClimb(ACharacter* Character);
};
